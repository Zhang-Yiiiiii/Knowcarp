"""推荐系统召回层：多路召回 + 抽象基类。

设计见 docs/recommendation-design.md §4 / §4.2 / §4.3：
- VectorRecall      ：冻结 bge 向量召回（MVP 主线，A0）
- PopularityRecall  ：按阅读次数 + 新鲜度排序的热度兜底（冷启动主用）
- ItemCFRecall      ：协同过滤的占位（待真实阅读数据再启用）

P1 阶段不引入 PostRepository 抽象，召回器直接读 RecoDataset；P4 串
API 时再做仓储解耦。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter, defaultdict

import numpy as np

from app.reco.encoder import BaseTextEncoder
from app.reco.schemas import Post, RecoDataset


def _l2_normalize(array: np.ndarray) -> np.ndarray:
    """对最后一维做 L2 归一化（零向量保持为零）；支持 1D / 2D。

    bge 默认输出未归一化向量，归一化后点积即余弦相似度，避免帖子向量
    模长差异污染召回排序。
    """

    norms = np.linalg.norm(array, axis=-1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return array / norms


class BaseRecall(ABC):
    """召回器抽象基类。"""

    @abstractmethod
    def recall(self, user_id: str, top_n: int) -> list[str]:
        """对给定用户返回不超过 ``top_n`` 个候选 ``post_id``。"""


class VectorRecall(BaseRecall):
    """冻结 bge 向量召回（设计稿 §4.2 A0）。

    - 帖子向量：每篇帖子的 ``title + content`` 用冻结 encoder 编码。
    - 用户向量：该用户在 ``train_events`` 中的搜索 query + 已读帖子文本
      的等权平均；**只使用 train**，避免 val/test 数据泄漏。
    - 召回：向量均 L2 归一化，用户向量与帖子向量做点积（即余弦相似度），取 top-N。
    - **冷启动**（用户在 train 中没有任何行为）返回空列表，由上层
      （PopularityRecall）兜底。
    """

    def __init__(self, encoder: BaseTextEncoder, dataset: RecoDataset) -> None:
        """构造时预算用户向量与帖子向量。"""

        self._encoder = encoder
        self._post_ids: list[str] = [post.post_id for post in dataset.posts]
        self._post_vectors = self._encode_posts(dataset.posts)
        self._user_vectors = self._encode_users(dataset)

    def recall(self, user_id: str, top_n: int) -> list[str]:
        """返回与该用户向量点积最高的 top_n 个 post_id。"""

        if top_n <= 0 or not self._post_ids:
            return []
        user_vec = self._user_vectors.get(user_id)
        if user_vec is None:
            return []

        scores = self._post_vectors @ user_vec
        n = min(top_n, len(self._post_ids))
        top_idx = np.argsort(-scores, kind="stable")[:n]
        return [self._post_ids[int(i)] for i in top_idx]

    def _encode_posts(self, posts: tuple[Post, ...]) -> np.ndarray:
        """对所有帖子文本批量编码。"""

        if not posts:
            return np.zeros((0, self._encoder.dimension), dtype=np.float32)
        texts = [self._post_text(post) for post in posts]
        encoded = self._encoder.encode(texts).astype(np.float32, copy=False)
        return _l2_normalize(encoded)

    def _encode_users(self, dataset: RecoDataset) -> dict[str, np.ndarray]:
        """按 train_events 聚合每个用户的相关文本并取平均。"""

        post_text_by_id = {post.post_id: self._post_text(post) for post in dataset.posts}
        per_user_texts: dict[str, list[str]] = defaultdict(list)
        for event in dataset.train_events:
            if event.event_type == "search":
                per_user_texts[event.user_id].append(event.target)
            elif event.event_type == "read":
                text = post_text_by_id.get(event.target)
                if text:
                    per_user_texts[event.user_id].append(text)

        vectors: dict[str, np.ndarray] = {}
        for user_id, texts in per_user_texts.items():
            if not texts:
                continue
            encoded = _l2_normalize(
                self._encoder.encode(texts).astype(np.float32, copy=False)
            )
            vectors[user_id] = _l2_normalize(encoded.mean(axis=0))
        return vectors

    @staticmethod
    def _post_text(post: Post) -> str:
        """把帖子标题与正文拼成单条编码文本。"""

        return f"{post.title} {post.content}"


class PopularityRecall(BaseRecall):
    """按阅读次数 + 新鲜度排序的兜底召回（设计稿 §4.3-C）。

    用 ``train_events`` 中的 read 行为做计数；阅读次数相同时按
    ``created_at`` 降序破解（新帖子优先）；再以 post_id 升序保稳定。
    """

    def __init__(self, dataset: RecoDataset) -> None:
        """根据 train_events 计算全局热度排序。"""

        self._ranking = self._rank(dataset)

    def recall(self, user_id: str, top_n: int) -> list[str]:
        """返回热度排序的 top_n 个 post_id（不依赖用户）。"""

        del user_id  # 全局热度
        if top_n <= 0:
            return []
        return list(self._ranking[:top_n])

    @staticmethod
    def _rank(dataset: RecoDataset) -> list[str]:
        """按 (阅读次数 ↓, created_at ↓, post_id ↑) 给所有帖子排序。"""

        read_count: Counter[str] = Counter()
        for event in dataset.train_events:
            if event.event_type == "read":
                read_count[event.target] += 1

        ranked = sorted(
            dataset.posts,
            key=lambda post: (
                -read_count.get(post.post_id, 0),
                -post.created_at,
                post.post_id,
            ),
        )
        return [post.post_id for post in ranked]


class ItemCFRecall(BaseRecall):
    """协同过滤召回的占位（设计稿 §3 / §4.3-B）。

    ItemCF 依赖真实的多用户阅读重叠矩阵，合成数据的共现完全由兴趣
    分布决定、与 VectorRecall 高度冗余；推迟到真实阅读行为积累后
    再启用。P1 仅保留接口占位，``recall`` 始终返回空列表。
    """

    def __init__(self, dataset: RecoDataset) -> None:
        """保留构造签名，便于未来真实启用时无缝替换。"""

        del dataset  # 占位，未启用

    def recall(self, user_id: str, top_n: int) -> list[str]:
        """占位实现：始终返回空列表，让上层走 PopularityRecall 兜底。"""

        del user_id, top_n
        return []
