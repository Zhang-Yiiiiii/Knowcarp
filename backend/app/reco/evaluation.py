"""推荐召回的离线评估工具：ground-truth 构建、随机基线、指标聚合。

设计见 docs/recommendation-design.md §6 / §8 P1.5。
留出评估：用 ``test_events`` 里用户真实 read 过的帖子作为相关 ground-truth，
检验仅凭 train 信息构建的召回器能否提前把它们排进 top-K。
"""

from __future__ import annotations

import random
from collections import defaultdict
from statistics import mean

from app.reco.metrics import hit_rate_at_k, ndcg_at_k, recall_at_k
from app.reco.recall import BaseRecall
from app.reco.schemas import RecoDataset


def build_ground_truth(dataset: RecoDataset) -> dict[str, set[str]]:
    """用 test_events 里的 read 行为构建每个用户的相关帖子集合。

    Args:
        dataset: 含三划分的合成数据集。

    Returns:
        ``user_id -> {该用户在 test 期 read 过的 post_id}``。
    """

    ground_truth: dict[str, set[str]] = defaultdict(set)
    for event in dataset.test_events:
        if event.event_type == "read":
            ground_truth[event.user_id].add(event.target)
    return dict(ground_truth)


class RandomRecall(BaseRecall):
    """随机召回基线（指标下限）。

    每个用户用 ``seed:user_id`` 派生独立的确定性随机流，保证可复现
    且不同用户结果不同。
    """

    def __init__(self, dataset: RecoDataset, seed: int = 0) -> None:
        """记录候选帖子与随机种子。"""

        self._post_ids = [post.post_id for post in dataset.posts]
        self._seed = seed

    def recall(self, user_id: str, top_n: int) -> list[str]:
        """随机抽取不超过 top_n 个 post_id。"""

        if top_n <= 0 or not self._post_ids:
            return []
        rng = random.Random(f"{self._seed}:{user_id}")
        n = min(top_n, len(self._post_ids))
        return rng.sample(self._post_ids, n)


def evaluate_recaller(
    recaller: BaseRecall,
    ground_truth: dict[str, set[str]],
    k: int,
) -> dict[str, float]:
    """对所有有相关项的用户评估召回器，返回平均指标。

    Args:
        recaller: 待评估的召回器。
        ground_truth: ``build_ground_truth`` 的产物。
        k: 截断位置。

    Returns:
        含 ``recall`` / ``ndcg`` / ``hit_rate``（在用户上取平均）以及
        ``n_users``（参与评估的用户数）的字典。
    """

    recalls: list[float] = []
    ndcgs: list[float] = []
    hits: list[float] = []

    for user_id, relevant in ground_truth.items():
        if not relevant:
            continue
        recommended = recaller.recall(user_id, k)
        recalls.append(recall_at_k(recommended, relevant, k))
        ndcgs.append(ndcg_at_k(recommended, relevant, k))
        hits.append(hit_rate_at_k(recommended, relevant, k))

    if not recalls:
        return {"recall": 0.0, "ndcg": 0.0, "hit_rate": 0.0, "n_users": 0}

    return {
        "recall": mean(recalls),
        "ndcg": mean(ndcgs),
        "hit_rate": mean(hits),
        "n_users": float(len(recalls)),
    }
