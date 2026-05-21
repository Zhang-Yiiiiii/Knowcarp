"""Tests for the P3 weighted ranking layer."""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.ranking import ScoredCandidate, WeightedScorer


def _cand(post_id: str, board_id: str = "A", created_at: int = 0, **signals) -> ScoredCandidate:
    return ScoredCandidate(
        post_id=post_id, board_id=board_id, created_at=created_at, signals=dict(signals)
    )


def test_weighted_scorer_computes_linear_combination() -> None:
    """打分是各信号 × 权重之和。"""

    scorer = WeightedScorer({"vector_sim": 1.0, "popularity": 0.5})
    # 0.8*1.0 + 0.4*0.5 = 1.0
    assert scorer.score_one(_cand("p1", vector_sim=0.8, popularity=0.4)) == pytest.approx(
        1.0
    )


def test_weighted_scorer_ignores_signals_without_weight() -> None:
    """未配置权重的信号按 0 处理。"""

    scorer = WeightedScorer({"vector_sim": 1.0})
    assert scorer.score_one(_cand("p1", vector_sim=0.5, unknown=99.0)) == pytest.approx(
        0.5
    )


def test_rank_orders_by_score_desc() -> None:
    """rank 按得分降序排列并写入 score。"""

    scorer = WeightedScorer({"vector_sim": 1.0})
    ranked = scorer.rank(
        [
            _cand("p1", vector_sim=0.2),
            _cand("p2", vector_sim=0.9),
            _cand("p3", vector_sim=0.5),
        ]
    )
    assert [c.post_id for c in ranked] == ["p2", "p3", "p1"]
    assert ranked[0].score == pytest.approx(0.9)


def test_rank_is_monotonic_in_positive_signal() -> None:
    """正权重信号越大，得分越高（打分单调性）。"""

    scorer = WeightedScorer({"vector_sim": 1.0})
    low = scorer.score_one(_cand("p", vector_sim=0.3))
    high = scorer.score_one(_cand("p", vector_sim=0.7))
    assert high > low
