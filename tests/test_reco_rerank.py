"""Tests for the P3 rerank / filter layer."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.ranking import ScoredCandidate
from app.reco.rerank import apply_board_quota, dedupe, filter_excluded, rerank


def _c(post_id: str, board_id: str, score: float = 0.0) -> ScoredCandidate:
    return ScoredCandidate(post_id=post_id, board_id=board_id, score=score)


def test_dedupe_keeps_first_occurrence() -> None:
    """按 post_id 去重，保留先出现的。"""

    cands = [_c("p1", "A"), _c("p2", "B"), _c("p1", "A")]
    assert [c.post_id for c in dedupe(cands)] == ["p1", "p2"]


def test_filter_excluded_removes_read() -> None:
    """过滤掉已读帖子。"""

    cands = [_c("p1", "A"), _c("p2", "B"), _c("p3", "A")]
    assert [c.post_id for c in filter_excluded(cands, {"p2"})] == ["p1", "p3"]


def test_board_quota_caps_per_board() -> None:
    """每个板块最多保留 max_per_board 篇。"""

    cands = [_c("a1", "A"), _c("a2", "A"), _c("a3", "A"), _c("b1", "B")]
    result = apply_board_quota(cands, max_per_board=2)
    assert [c.post_id for c in result] == ["a1", "a2", "b1"]


def test_rerank_full_pipeline() -> None:
    """去重 → 过滤已读 → 板块配额 → 截断 top_k 串联正确。"""

    cands = [
        _c("a1", "A", 0.9),
        _c("a2", "A", 0.8),
        _c("a3", "A", 0.7),
        _c("b1", "B", 0.6),
        _c("a1", "A", 0.5),  # 重复 a1
    ]
    result = rerank(cands, exclude_post_ids={"a2"}, max_per_board=2, top_k=3)
    # dedupe→ a1,a2,a3,b1 ; 排除 a2→ a1,a3,b1 ; A 配额 2→ a1,a3,b1 ; top3→ a1,a3,b1
    assert [c.post_id for c in result] == ["a1", "a3", "b1"]


def test_rerank_preserves_descending_order() -> None:
    """重排不打乱原有降序。"""

    cands = [_c("p1", "A", 0.9), _c("p2", "B", 0.5)]
    assert [c.score for c in rerank(cands, top_k=5)] == [0.9, 0.5]
