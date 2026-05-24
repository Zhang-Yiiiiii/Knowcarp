"""在线帖子推荐适配层。

该模块把真实 SQLite 帖子库和搜索日志适配到推荐算法核心，避免 API 层
直接拼排序逻辑；bge 向量召回不可用时会自动降级到热度 / 新鲜度召回。
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.config import settings
from app.persistence.post_store import PostStore
from app.reco.encoder import BaseTextEncoder, BgeTextEncoder
from app.reco.pipeline import RecommendationPipeline
from app.reco.recall import BaseRecall, _l2_normalize
from app.reco.repository import BehaviorRepository, PostRepository
from app.reco.schemas import Post


class PostStoreRepository(PostRepository):
    """把真实帖子库暴露为推荐算法需要的 PostRepository。"""

    def __init__(self, store: PostStore) -> None:
        self._store = store

    def get_post(self, post_id: str) -> Post | None:
        record = self._store.get_post(post_id)
        if record is None:
            return None
        return _record_to_post(record)

    def all_posts(self) -> list[Post]:
        records = self._store.list_posts(limit=1000)
        return [_record_to_post(record) for record in records]


class NoReadBehaviorRepository(BehaviorRepository):
    """当前尚无阅读埋点，因此在线推荐不做已读过滤。"""

    def read_post_ids(self, user_id: str) -> set[str]:
        del user_id
        return set()


class OnlineBehaviorRepository(BehaviorRepository):
    """从真实帖子行为埋点读取用户已消费帖子。"""

    def __init__(self, store: PostStore) -> None:
        self._store = store

    def read_post_ids(self, user_id: str) -> set[str]:
        return self._store.consumed_post_ids(user_id)

    def event_user_ids(self) -> set[str]:
        """Return users that have tracked post behavior events."""

        return self._store.event_user_ids()


class OnlinePopularityRecall(BaseRecall):
    """基于真实帖子库的热度 / 新鲜度召回。"""

    def __init__(self, post_repo: PostRepository) -> None:
        # PostStoreRepository.all_posts() 保留帖子库的 feed 排序：
        # created_at DESC、like_count DESC、post_id ASC。
        self._ranking = [post.post_id for post in post_repo.all_posts()]

    def recall(self, user_id: str, top_n: int) -> list[str]:
        del user_id
        if top_n <= 0:
            return []
        return self._ranking[:top_n]


class OnlineVectorRecall(BaseRecall):
    """用真实搜索日志构造用户向量，并从真实帖子库做 bge 语义召回。"""

    def __init__(
        self,
        *,
        post_repo: PostRepository,
        behavior_repo: OnlineBehaviorRepository | None = None,
        encoder: BaseTextEncoder,
        query_log_path: Path,
    ) -> None:
        posts = post_repo.all_posts()
        self._post_ids = [post.post_id for post in posts]
        self._post_vectors = self._encode_posts(posts, encoder)
        self._user_vectors = self._encode_users(
            query_log_path,
            encoder,
            post_text_by_id={post.post_id: f"{post.title} {post.content}" for post in posts},
            behavior_repo=behavior_repo,
        )

    def recall(self, user_id: str, top_n: int) -> list[str]:
        if top_n <= 0 or not self._post_ids:
            return []
        user_vec = self._user_vectors.get(user_id)
        if user_vec is None:
            return []
        scores = self._post_vectors @ user_vec
        n = min(top_n, len(self._post_ids))
        top_idx = np.argsort(-scores, kind="stable")[:n]
        return [self._post_ids[int(index)] for index in top_idx]

    @staticmethod
    def _encode_posts(posts: list[Post], encoder: BaseTextEncoder) -> np.ndarray:
        if not posts:
            return np.zeros((0, encoder.dimension), dtype=np.float32)
        texts = [f"{post.title} {post.content}" for post in posts]
        encoded = np.asarray(encoder.encode(texts), dtype=np.float32)
        return _l2_normalize(encoded)

    @staticmethod
    def _encode_users(
        query_log_path: Path,
        encoder: BaseTextEncoder,
        *,
        post_text_by_id: dict[str, str] | None = None,
        behavior_repo: OnlineBehaviorRepository | None = None,
    ) -> dict[str, np.ndarray]:
        texts_by_user: dict[str, list[str]] = defaultdict(list)
        if query_log_path.exists():
            with query_log_path.open("r", encoding="utf-8") as file:
                for line in file:
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    user_id = str(record.get("user_id") or "").strip()
                    question = str(record.get("question") or "").strip()
                    if user_id and question:
                        texts_by_user[user_id].append(question)

        if behavior_repo is not None and post_text_by_id is not None:
            user_ids = set(texts_by_user) | _event_user_ids(behavior_repo)
            for event_user_id in user_ids:
                for post_id in behavior_repo.read_post_ids(event_user_id):
                    text = post_text_by_id.get(post_id)
                    if text:
                        texts_by_user[event_user_id].append(text)

        vectors: dict[str, np.ndarray] = {}
        for user_id, texts in texts_by_user.items():
            encoded = _l2_normalize(np.asarray(encoder.encode(texts), dtype=np.float32))
            vectors[user_id] = _l2_normalize(encoded.mean(axis=0))
        return vectors


def build_online_pipeline(store: PostStore) -> RecommendationPipeline:
    """构造真实帖子库驱动的在线推荐流水线。"""

    post_repo = PostStoreRepository(store)
    behavior_repo = OnlineBehaviorRepository(store)
    recallers: dict[str, BaseRecall] = {}
    vector = _try_build_vector_recall(post_repo, behavior_repo)
    if vector is not None:
        recallers["vector"] = vector
    recallers["popularity"] = OnlinePopularityRecall(post_repo)
    return RecommendationPipeline(
        recallers,
        post_repo,
        behavior_repo,
        max_per_board=3,
    )


def _try_build_vector_recall(
    post_repo: PostRepository,
    behavior_repo: OnlineBehaviorRepository,
) -> BaseRecall | None:
    """尝试构造 bge 向量召回；失败时返回 None 让在线接口降级。"""

    model_path = os.environ.get("RECO_BGE_MODEL_PATH") or settings.embedding_model
    if not _is_local_model_available(model_path):
        return None
    try:
        encoder = BgeTextEncoder(model_path=model_path)
        return OnlineVectorRecall(
            post_repo=post_repo,
            behavior_repo=behavior_repo,
            encoder=encoder,
            query_log_path=settings.logs_dir / "query_log.jsonl",
        )
    except Exception:
        return None


def _is_local_model_available(model_path: str) -> bool:
    """只在本地模型路径存在时启用在线向量召回，避免请求时联网下载模型。"""

    path = Path(model_path).expanduser()
    return path.exists()


def _record_to_post(record: Any) -> Post:
    """把 PostStore 的记录转换为推荐内部帖子结构。"""

    return Post(
        post_id=record.post_id,
        board_id=record.board,
        title=record.title,
        content=record.content,
        created_at=_timestamp(record.created_at),
    )


def _timestamp(value: str) -> int:
    """把 ISO 时间字符串转换为秒级时间戳，解析失败时返回 0。"""

    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def _event_user_ids(behavior_repo: OnlineBehaviorRepository) -> set[str]:
    """Best-effort enumerate users with post events for vector recall bootstrap."""

    return behavior_repo.event_user_ids()
