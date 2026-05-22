"""Tests for the P6 learned (logistic regression) ranker.

用 torch 训练，但用构造的小特征验证，不加载 bge。
"""

import math
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.learned_ranker import LogisticRanker, train_logistic_ranker
from app.reco.ranking import ScoredCandidate


def _cand(post_id: str = "p", **signals) -> ScoredCandidate:
    return ScoredCandidate(post_id=post_id, board_id="A", signals=dict(signals))


def _cand_from_features(post_id: str, vector, names) -> ScoredCandidate:
    return ScoredCandidate(
        post_id=post_id,
        board_id="A",
        signals={name: float(value) for name, value in zip(names, vector)},
    )


def test_logistic_ranker_score_is_sigmoid() -> None:
    """打分等于 sigmoid(w·x + b)。"""

    ranker = LogisticRanker(["a", "b"], weights=[1.0, 2.0], bias=0.0)
    # logit = 1*1.0 + 2*0.5 = 2.0
    assert ranker.score_one(_cand(a=1.0, b=0.5)) == pytest.approx(
        1.0 / (1.0 + math.exp(-2.0))
    )


def test_logistic_ranker_ranks_by_predicted_probability() -> None:
    """按预测点击概率降序。"""

    ranker = LogisticRanker(["a"], weights=[1.0], bias=0.0)
    ranked = ranker.rank([_cand("p1", a=0.1), _cand("p2", a=0.9)])
    assert [c.post_id for c in ranked] == ["p2", "p1"]


def test_train_logistic_ranker_separates_classes() -> None:
    """在可分数据上训练后，正样本平均预测概率高于负样本。"""

    rng = np.random.default_rng(0)
    names = ["f0", "f1", "f2"]
    positives = rng.normal(1.0, 0.3, size=(50, 3))
    negatives = rng.normal(-1.0, 0.3, size=(50, 3))
    features = np.vstack([positives, negatives])
    labels = np.array([1] * 50 + [0] * 50)

    ranker = train_logistic_ranker(features, labels, names, epochs=300)

    pos_probs = [
        ranker.predict_proba_one(_cand_from_features(f"p{i}", positives[i], names))
        for i in range(50)
    ]
    neg_probs = [
        ranker.predict_proba_one(_cand_from_features(f"n{i}", negatives[i], names))
        for i in range(50)
    ]
    assert np.mean(pos_probs) > np.mean(neg_probs)
