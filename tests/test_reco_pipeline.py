"""Tests for the P4 recommendation pipeline.

用手控帖子 + fake 召回器，不加载 bge，验证召回融合、过滤已读、top_k、
冷启动兜底、推荐理由。
"""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.pipeline import RecoItem, RecommendationPipeline
from app.reco.recall import BaseRecall
from app.reco.repository import BehaviorRepository, InMemoryPostRepository
from app.reco.schemas import Post


def _posts() -> list[Post]:
    return [
        Post("p1", "A", "标题1", "正文", 0),
        Post("p2", "B", "标题2", "正文", 1),
        Post("p3", "A", "标题3", "正文", 2),
    ]


class _FixedRecall(BaseRecall):
    """返回固定候选列表的 fake 召回器。"""

    def __init__(self, ids_by_user: dict[str, list[str]]) -> None:
        self._ids_by_user = ids_by_user

    def recall(self, user_id: str, top_n: int) -> list[str]:
        return self._ids_by_user.get(user_id, [])[:top_n]


class _FakeReadRepo(BehaviorRepository):
    def __init__(self, read_by_user: dict[str, set[str]]) -> None:
        self._read = read_by_user

    def read_post_ids(self, user_id: str) -> set[str]:
        return set(self._read.get(user_id, set()))


def _pipeline(*, vector=None, popularity=None, read=None, **kwargs) -> RecommendationPipeline:
    recallers = {}
    if vector is not None:
        recallers["vector"] = _FixedRecall(vector)
    if popularity is not None:
        recallers["popularity"] = _FixedRecall(popularity)
    return RecommendationPipeline(
        recallers,
        InMemoryPostRepository(_posts()),
        _FakeReadRepo(read or {}),
        **kwargs,
    )


def test_pipeline_returns_reco_items_ranked() -> None:
    """返回 RecoItem，召回名次最靠前的得分最高。"""

    # 关掉 freshness 权重，隔离出"召回名次 → 排序"这一关系
    pipe = _pipeline(vector={"u1": ["p2", "p1", "p3"]}, weights={"vector": 1.0})
    items = pipe.recommend("u1", top_k=2)

    assert len(items) == 2
    assert all(isinstance(item, RecoItem) for item in items)
    assert items[0].post_id == "p2"
    assert items[0].title == "标题2"
    assert items[0].board == "B"
    assert items[0].reason


def test_pipeline_filters_read_posts() -> None:
    """已读帖子不出现在推荐结果中。"""

    pipe = _pipeline(vector={"u1": ["p1", "p2", "p3"]}, read={"u1": {"p2"}})
    ids = [item.post_id for item in pipe.recommend("u1", top_k=5)]

    assert "p2" not in ids
    assert set(ids) == {"p1", "p3"}


def test_pipeline_can_disable_consumed_filter_for_debugging() -> None:
    """本地调试时可关闭已消费过滤，保留已读帖子观察推荐排序。"""

    pipe = _pipeline(
        vector={"u1": ["p1", "p2", "p3"]},
        read={"u1": {"p2"}},
        weights={"vector": 1.0},
    )
    ids = [
        item.post_id
        for item in pipe.recommend("u1", top_k=5, filter_consumed=False)
    ]

    assert ids == ["p1", "p2", "p3"]


def test_pipeline_respects_top_k() -> None:
    """top_k 限制返回数量。"""

    pipe = _pipeline(vector={"u1": ["p1", "p2", "p3"]})
    assert len(pipe.recommend("u1", top_k=1)) == 1


def test_pipeline_cold_start_falls_back_to_popularity() -> None:
    """vector 召回为空时，结果来自 popularity 兜底路。"""

    pipe = _pipeline(
        vector={},  # u1 无 vector 召回（冷启动）
        popularity={"u1": ["p3", "p1"]},
    )
    ids = [item.post_id for item in pipe.recommend("u1", top_k=5)]
    assert ids == ["p3", "p1"]


def test_pipeline_reason_reflects_dominant_signal() -> None:
    """理由反映主导信号。"""

    pipe = _pipeline(popularity={"u1": ["p1"]}, weights={"popularity": 1.0})
    items = pipe.recommend("u1", top_k=1)
    assert items[0].reason == "近期热门"
