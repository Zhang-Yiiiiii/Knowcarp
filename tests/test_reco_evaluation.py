"""Tests for recommendation evaluation helpers.

覆盖 ground-truth 构建、随机基线召回、指标聚合；用手控小数据集，
不加载 bge。
"""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.evaluation import RandomRecall, build_ground_truth, evaluate_recaller
from app.reco.recall import BaseRecall
from app.reco.schemas import BehaviorEvent, Board, Post, RecoDataset, SyntheticUser

_BOARDS = (Board("A", "A板块", ("aa1",)), Board("B", "B板块", ("bb1",)))
_POSTS = (
    Post("p-A-1", "A", "t", "c", 0),
    Post("p-A-2", "A", "t", "c", 1),
    Post("p-B-1", "B", "t", "c", 2),
    Post("p-B-2", "B", "t", "c", 3),
)


def _dataset(*, train=(), val=(), test=(), users=None) -> RecoDataset:
    if users is None:
        users = (SyntheticUser("u1", {"A": 0.5, "B": 0.5}),)
    return RecoDataset(
        _BOARDS, _POSTS, tuple(users), tuple(train), tuple(val), tuple(test)
    )


class _PerfectRecall(BaseRecall):
    """总是把用户的相关帖子排前的"满分"召回器（测试用）。"""

    def __init__(self, ground_truth: dict[str, set[str]]) -> None:
        self._gt = ground_truth

    def recall(self, user_id: str, top_n: int) -> list[str]:
        return list(self._gt.get(user_id, set()))[:top_n]


class _EmptyRecall(BaseRecall):
    """永远返回空的召回器（测试用）。"""

    def recall(self, user_id: str, top_n: int) -> list[str]:
        return []


def test_build_ground_truth_uses_test_reads_only() -> None:
    """ground-truth 只取 test_events 里的 read 行为。"""

    test = [
        BehaviorEvent("u1", "read", "p-A-1", "A", 10),
        BehaviorEvent("u1", "read", "p-A-2", "A", 11),
        BehaviorEvent("u1", "search", "aa1", "A", 12),  # search 不计入
    ]
    train = [BehaviorEvent("u1", "read", "p-B-1", "B", 0)]  # train 不计入
    gt = build_ground_truth(_dataset(train=train, test=test))
    assert gt == {"u1": {"p-A-1", "p-A-2"}}


def test_random_recall_returns_valid_top_n() -> None:
    """随机召回返回 top_n 个合法 post_id。"""

    dataset = _dataset()
    result = RandomRecall(dataset, seed=1).recall("u1", top_n=3)
    assert len(result) == 3
    assert set(result) <= {post.post_id for post in dataset.posts}


def test_random_recall_is_reproducible_per_user() -> None:
    """同种子同用户的随机召回可复现。"""

    dataset = _dataset()
    assert RandomRecall(dataset, seed=1).recall("u1", 4) == RandomRecall(
        dataset, seed=1
    ).recall("u1", 4)


def test_evaluate_perfect_recaller_scores_one() -> None:
    """满分召回器在 Recall/NDCG/HitRate 上都得 1.0。"""

    test = [
        BehaviorEvent("u1", "read", "p-A-1", "A", 10),
        BehaviorEvent("u1", "read", "p-A-2", "A", 11),
    ]
    dataset = _dataset(test=test)
    gt = build_ground_truth(dataset)
    metrics = evaluate_recaller(_PerfectRecall(gt), gt, k=5)
    assert metrics["recall"] == 1.0
    assert metrics["hit_rate"] == 1.0
    assert metrics["ndcg"] == 1.0
    assert metrics["n_users"] == 1


def test_evaluate_empty_recaller_scores_zero() -> None:
    """空召回器在所有指标上得 0.0，但仍计入用户数。"""

    test = [BehaviorEvent("u1", "read", "p-A-1", "A", 10)]
    dataset = _dataset(test=test)
    gt = build_ground_truth(dataset)
    metrics = evaluate_recaller(_EmptyRecall(), gt, k=5)
    assert metrics["recall"] == 0.0
    assert metrics["hit_rate"] == 0.0
    assert metrics["n_users"] == 1
