"""Tests for recommendation evaluation metrics.

每个用例都用手算的小例子验证指标实现，便于核对正确性（P0 设计要求）。
"""

import math
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.metrics import coverage, hit_rate_at_k, ndcg_at_k, recall_at_k


# ---------- recall_at_k ----------


def test_recall_at_k_counts_hits_within_top_k() -> None:
    """Recall@k = top-k 内命中的相关项数 / 相关项总数。"""

    # top-3 = {a, b, c}；relevant = {b, d, e}；命中 {b} → 1/3
    assert recall_at_k(["a", "b", "c", "d"], {"b", "d", "e"}, k=3) == pytest.approx(
        1 / 3
    )


def test_recall_at_k_only_considers_first_k() -> None:
    """命中项排在第 k 位之后则不计入。"""

    # top-2 = {a, b}；relevant = {d}，d 在第 4 位 → 0
    assert recall_at_k(["a", "b", "c", "d"], {"d"}, k=2) == 0.0


def test_recall_at_k_k_exceeds_list_length() -> None:
    """k 超过推荐列表长度时按整个列表计算。"""

    # 列表仅 2 项，top = {a, b}；relevant = {a, b, c} → 2/3
    assert recall_at_k(["a", "b"], {"a", "b", "c"}, k=5) == pytest.approx(2 / 3)


def test_recall_at_k_perfect_and_zero() -> None:
    """全部命中得 1.0，全部未命中得 0.0。"""

    assert recall_at_k(["a", "b"], {"a", "b"}, k=2) == 1.0
    assert recall_at_k(["x", "y"], {"a"}, k=2) == 0.0


def test_recall_at_k_empty_relevant_is_zero() -> None:
    """没有相关项时定义为 0.0，避免除零。"""

    assert recall_at_k(["a", "b"], set(), k=2) == 0.0


# ---------- hit_rate_at_k ----------


def test_hit_rate_at_k_hit_and_miss() -> None:
    """top-k 命中任意相关项得 1.0，否则 0.0。"""

    assert hit_rate_at_k(["a", "b", "c"], {"c"}, k=3) == 1.0
    # c 在第 3 位，top-2 取不到 → 0.0
    assert hit_rate_at_k(["a", "b", "c"], {"c"}, k=2) == 0.0


def test_hit_rate_at_k_empty_relevant_is_zero() -> None:
    """没有相关项时为 0.0。"""

    assert hit_rate_at_k(["a"], set(), k=1) == 0.0


# ---------- ndcg_at_k ----------


def test_ndcg_at_k_imperfect_ranking() -> None:
    """NDCG@k 手算验证：命中所处位置影响得分。"""

    # recommended = [a, b, c]，relevant = {a, c}，k=3，命中向量 rel = [1, 0, 1]
    # DCG  = 1/log2(2) + 0/log2(3) + 1/log2(4) = 1 + 0 + 0.5 = 1.5
    # IDCG = 1/log2(2) + 1/log2(3)             = 1 + 0.6309298 = 1.6309298
    idcg = 1.0 + 1.0 / math.log2(3)
    expected = 1.5 / idcg
    assert ndcg_at_k(["a", "b", "c"], {"a", "c"}, k=3) == pytest.approx(expected)
    # 同时锚定到具体数值，确认上面的推导无误
    assert ndcg_at_k(["a", "b", "c"], {"a", "c"}, k=3) == pytest.approx(
        0.9197208, abs=1e-6
    )


def test_ndcg_at_k_perfect_ranking_is_one() -> None:
    """相关项全部排在最前时 NDCG = 1.0。"""

    assert ndcg_at_k(["a", "b", "c"], {"a", "b"}, k=3) == pytest.approx(1.0)


def test_ndcg_at_k_no_hit_and_empty_relevant() -> None:
    """无命中或无相关项时 NDCG = 0.0。"""

    assert ndcg_at_k(["x", "y"], {"a"}, k=2) == 0.0
    assert ndcg_at_k(["a", "b"], set(), k=2) == 0.0


# ---------- coverage ----------


def test_coverage_fraction_of_catalog() -> None:
    """Coverage = 被推荐覆盖的不同物品数 / 物品库总数。"""

    # 两个推荐列表共覆盖 {a, b, c}，物品库 {a, b, c, d} → 3/4
    recommendations = [["a", "b"], ["b", "c"]]
    assert coverage(recommendations, {"a", "b", "c", "d"}) == pytest.approx(0.75)


def test_coverage_full_and_empty() -> None:
    """全覆盖得 1.0；空物品库定义为 0.0。"""

    assert coverage([["a", "b"]], {"a", "b"}) == 1.0
    assert coverage([], set()) == 0.0


# ---------- 边界 ----------


def test_non_positive_k_returns_zero() -> None:
    """k <= 0 时所有 @k 指标返回 0.0。"""

    assert recall_at_k(["a"], {"a"}, k=0) == 0.0
    assert hit_rate_at_k(["a"], {"a"}, k=0) == 0.0
    assert ndcg_at_k(["a"], {"a"}, k=-1) == 0.0
