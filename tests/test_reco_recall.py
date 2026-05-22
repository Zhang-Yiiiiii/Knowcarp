"""Tests for the recommendation recall layer.

避免实测加载 bge；使用一个基于板块关键词的确定性 FakeBoardEncoder，
让"包含某板块关键词的文本"刚好命中该板块对应维度，便于精确断言
VectorRecall 的行为。
"""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.encoder import BaseTextEncoder
from app.reco.recall import BaseRecall, ItemCFRecall, PopularityRecall, VectorRecall
from app.reco.schemas import (
    BehaviorEvent,
    Board,
    Post,
    RecoDataset,
    SyntheticUser,
)


# ---------- 测试辅助 ----------


class _FakeBoardEncoder(BaseTextEncoder):
    """把含某板块关键词的文本映射到该板块对应的 one-hot 维度。"""

    def __init__(self, boards: tuple[Board, ...]) -> None:
        self._boards = boards
        self._dim = len(boards)

    def encode(self, texts):
        matrix = np.zeros((len(texts), self._dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for col, board in enumerate(self._boards):
                for keyword in board.keywords:
                    if keyword in text:
                        matrix[row, col] += 1.0
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0  # 防除零；无命中的文本保持全零
        return matrix / norms

    @property
    def dimension(self) -> int:
        return self._dim


_BOARDS: tuple[Board, ...] = (
    Board("A", "A板块", ("aa1", "aa2")),
    Board("B", "B板块", ("bb1", "bb2")),
    Board("C", "C板块", ("cc1", "cc2")),
)

_POSTS: tuple[Post, ...] = (
    Post("p-A-1", "A", "aa1 帖子", "aa2 内容", 0),
    Post("p-A-2", "A", "aa1 帖子", "aa2 内容", 1),
    Post("p-B-1", "B", "bb1 帖子", "bb2 内容", 2),
    Post("p-B-2", "B", "bb1 帖子", "bb2 内容", 3),
    Post("p-C-1", "C", "cc1 帖子", "cc2 内容", 4),
    Post("p-C-2", "C", "cc1 帖子", "cc2 内容", 5),
)


def _make_dataset(*, train_events, users=None) -> RecoDataset:
    """构造一个手控的合成 RecoDataset，方便逐项断言。"""

    if users is None:
        users = (SyntheticUser("u-A", {"A": 1.0, "B": 0.0, "C": 0.0}),)
    return RecoDataset(
        boards=_BOARDS,
        posts=_POSTS,
        users=tuple(users),
        train_events=tuple(train_events),
        val_events=(),
        test_events=(),
    )


# ---------- BaseRecall ----------


def test_base_recall_is_abstract() -> None:
    """BaseRecall 是抽象类，不能直接实例化。"""

    with pytest.raises(TypeError):
        BaseRecall()  # type: ignore[abstract]


# ---------- VectorRecall ----------


def test_vector_recall_returns_top_n_posts() -> None:
    """VectorRecall 对老用户返回 top_n 个 post_id。"""

    train = [BehaviorEvent("u-A", "search", "aa1", "A", 0)]
    dataset = _make_dataset(train_events=train)
    recall_obj = VectorRecall(encoder=_FakeBoardEncoder(dataset.boards), dataset=dataset)

    result = recall_obj.recall("u-A", top_n=3)
    assert len(result) == 3
    assert all(pid.startswith("p-") for pid in result)


def test_vector_recall_prefers_user_dominant_board() -> None:
    """用户行为集中在 A 板块时，A 板块帖子排在 top-N 最前 2 位。"""

    train = [
        BehaviorEvent("u-A", "search", "aa1 aa2 怎么办", "A", 0),
        BehaviorEvent("u-A", "read", "p-A-1", "A", 1),
        BehaviorEvent("u-A", "read", "p-A-2", "A", 2),
    ]
    dataset = _make_dataset(train_events=train)
    recall_obj = VectorRecall(encoder=_FakeBoardEncoder(dataset.boards), dataset=dataset)

    top = recall_obj.recall("u-A", top_n=4)
    assert set(top[:2]) == {"p-A-1", "p-A-2"}


def test_vector_recall_cold_start_returns_empty() -> None:
    """用户在 train_events 里没有任何行为时返回空，让上层兜底。"""

    train = [BehaviorEvent("u-other", "search", "aa1", "A", 0)]
    users = (
        SyntheticUser("u-other", {"A": 1.0, "B": 0.0, "C": 0.0}),
        SyntheticUser("u-cold", {"A": 0.0, "B": 1.0, "C": 0.0}),
    )
    dataset = _make_dataset(train_events=train, users=users)
    recall_obj = VectorRecall(encoder=_FakeBoardEncoder(dataset.boards), dataset=dataset)

    assert recall_obj.recall("u-cold", top_n=5) == []


# ---------- PopularityRecall ----------


def test_popularity_recall_ranks_by_read_count() -> None:
    """按 train_events 中的阅读次数降序。"""

    train = [
        BehaviorEvent("u1", "read", "p-A-1", "A", 0),
        BehaviorEvent("u1", "read", "p-A-1", "A", 1),
        BehaviorEvent("u1", "read", "p-A-1", "A", 2),
        BehaviorEvent("u2", "read", "p-B-1", "B", 0),
    ]
    users = (
        SyntheticUser("u1", {"A": 1.0, "B": 0.0, "C": 0.0}),
        SyntheticUser("u2", {"A": 0.0, "B": 1.0, "C": 0.0}),
    )
    dataset = _make_dataset(train_events=train, users=users)
    pop = PopularityRecall(dataset)

    assert pop.recall("anyone", top_n=2) == ["p-A-1", "p-B-1"]


def test_popularity_recall_breaks_ties_by_recency() -> None:
    """阅读次数相同时，created_at 大（更新）的帖子优先。"""

    dataset = _make_dataset(train_events=[])  # 全部 0 阅读
    pop = PopularityRecall(dataset)

    # 6 篇帖子 created_at=0..5；新的两篇是 p-C-2 (5) 和 p-C-1 (4)
    assert pop.recall("any", top_n=2) == ["p-C-2", "p-C-1"]


def test_popularity_recall_ignores_user_id() -> None:
    """热度召回不依赖用户身份。"""

    train = [BehaviorEvent("u1", "read", "p-A-1", "A", 0)]
    dataset = _make_dataset(train_events=train)
    pop = PopularityRecall(dataset)

    assert pop.recall("alice", top_n=6) == pop.recall("bob", top_n=6)


# ---------- ItemCFRecall（占位） ----------


def test_item_cf_recall_is_placeholder_returns_empty() -> None:
    """ItemCF 当前是占位实现（等真实阅读数据再启用），始终返回空。"""

    train = [BehaviorEvent("u-A", "read", "p-A-1", "A", 0)]
    dataset = _make_dataset(train_events=train)
    cf = ItemCFRecall(dataset)

    assert cf.recall("u-A", top_n=10) == []


# ---------- 向量归一化（S1 修复） ----------


def test_l2_normalize_unit_vectors_and_zero_safe() -> None:
    """_l2_normalize：非零向量变单位长度，零向量保持为零。"""

    from app.reco.recall import _l2_normalize

    matrix = np.array([[3.0, 4.0], [0.0, 0.0]], dtype=np.float32)
    out = _l2_normalize(matrix)
    assert np.allclose(out[0], [0.6, 0.8])
    assert np.allclose(np.linalg.norm(out[0]), 1.0)
    assert np.allclose(out[1], [0.0, 0.0])
