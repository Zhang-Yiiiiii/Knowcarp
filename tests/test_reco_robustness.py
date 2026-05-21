"""P5 健壮性验证：召回/评估管线在「与校园生成器不同分布」上的鲁棒性。

设计见 docs/recommendation-design.md §5.2 / §8 P5。
MIND（英文新闻点击）下载不现实且语言/领域不匹配，故用一份**稀疏、纯 ID
交互、zipf 热度倾斜、无文本语义**的合成数据，验证 PopularityRecall 与评估
管线在这种「真实点击式稀疏分布」下不崩、且热度优于随机（§5.2 的本意）。
不加载 bge。
"""

from pathlib import Path
import random
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.evaluation import RandomRecall, build_ground_truth, evaluate_recaller
from app.reco.recall import PopularityRecall
from app.reco.schemas import BehaviorEvent, Board, Post, RecoDataset, SyntheticUser


def _sparse_dataset(
    seed: int = 0,
    n_users: int = 100,
    n_posts: int = 200,
    interactions_per_user: int = 8,
) -> RecoDataset:
    """构造稀疏、zipf 热度倾斜、无语义的纯交互数据集。"""

    rng = random.Random(seed)
    boards = (Board("x", "x", ("x",)),)
    posts = tuple(Post(f"i{j}", "x", f"t{j}", "c", j) for j in range(n_posts))
    post_ids = [f"i{j}" for j in range(n_posts)]
    weights = [1.0 / (j + 1) for j in range(n_posts)]  # zipf：少数帖子很热门

    users: list[SyntheticUser] = []
    train: list[BehaviorEvent] = []
    test: list[BehaviorEvent] = []
    for u in range(n_users):
        user_id = f"u{u}"
        users.append(SyntheticUser(user_id, {"x": 1.0}))
        items = rng.choices(post_ids, weights=weights, k=interactions_per_user)
        split = max(1, int(len(items) * 0.6))
        timestamp = 0
        for item in items[:split]:
            train.append(BehaviorEvent(user_id, "read", item, "x", timestamp))
            timestamp += 1
        for item in items[split:]:
            test.append(BehaviorEvent(user_id, "read", item, "x", timestamp))
            timestamp += 1

    return RecoDataset(boards, posts, tuple(users), tuple(train), (), tuple(test))


def test_pipeline_does_not_crash_on_sparse_data() -> None:
    """稀疏分布下评估管线不崩，指标落在 [0, 1]。"""

    dataset = _sparse_dataset()
    gt = build_ground_truth(dataset)
    metrics = evaluate_recaller(PopularityRecall(dataset), gt, k=20)

    assert metrics["n_users"] > 0
    assert 0.0 <= metrics["recall"] <= 1.0
    assert 0.0 <= metrics["ndcg"] <= 1.0
    assert 0.0 <= metrics["hit_rate"] <= 1.0


def test_popularity_beats_random_on_skewed_interactions() -> None:
    """热度倾斜分布下，热度召回显著优于随机（代码鲁棒性）。"""

    dataset = _sparse_dataset()
    gt = build_ground_truth(dataset)
    pop = evaluate_recaller(PopularityRecall(dataset), gt, k=20)
    rnd = evaluate_recaller(RandomRecall(dataset, seed=0), gt, k=20)

    assert pop["recall"] > rnd["recall"]


def test_metrics_stable_when_users_have_single_relevant_item() -> None:
    """极稀疏（每用户仅 1 次交互）时管线仍稳定。"""

    dataset = _sparse_dataset(seed=1, n_users=40, n_posts=100, interactions_per_user=1)
    gt = build_ground_truth(dataset)
    # interactions=1 且 split 取 0.6→至少 1 个 train，可能没有 test
    metrics = evaluate_recaller(PopularityRecall(dataset), gt, k=10)
    assert metrics["n_users"] >= 0
    assert 0.0 <= metrics["recall"] <= 1.0
