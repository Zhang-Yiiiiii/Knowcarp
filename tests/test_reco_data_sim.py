"""Tests for the synthetic campus recommendation data generator.

覆盖：固定种子可复现、数据集形状、用户兴趣分布归一、train/val/test
三划分不重叠且完整、按用户时序切分、行为引用合法。
"""

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.data_sim import DEFAULT_BOARDS, SyntheticDataGenerator


def test_same_seed_is_reproducible() -> None:
    """同一种子两次生成得到完全相同的数据集。"""

    generator = SyntheticDataGenerator(seed=7)
    assert generator.generate() == generator.generate()


def test_different_seed_produces_different_events() -> None:
    """不同种子生成的行为数据不同。"""

    first = SyntheticDataGenerator(seed=1).generate()
    second = SyntheticDataGenerator(seed=2).generate()
    assert first.train_events != second.train_events


def test_dataset_shape_matches_parameters() -> None:
    """boards / posts / users / events 的数量与生成参数一致。"""

    generator = SyntheticDataGenerator(
        seed=0, n_users=12, n_posts_per_board=5, n_events_per_user=10
    )
    dataset = generator.generate()

    assert len(dataset.boards) == len(DEFAULT_BOARDS) == 7
    assert len(dataset.posts) == 7 * 5
    assert len(dataset.users) == 12
    assert len(dataset.all_events) == 12 * 10


def test_user_interest_distribution_is_normalized() -> None:
    """每个用户的兴趣分布覆盖所有板块、非负、且和为 1。"""

    dataset = SyntheticDataGenerator(seed=3).generate()
    board_ids = {board.board_id for board in dataset.boards}

    for user in dataset.users:
        assert set(user.interest_distribution) == board_ids
        assert all(p >= 0.0 for p in user.interest_distribution.values())
        assert sum(user.interest_distribution.values()) == pytest.approx(1.0)


def test_partition_is_disjoint_and_complete() -> None:
    """train/val/test 三划分两两不重叠，且并集等于全部行为。"""

    dataset = SyntheticDataGenerator(seed=5).generate()
    train = set(dataset.train_events)
    val = set(dataset.val_events)
    test = set(dataset.test_events)

    assert train & val == set()
    assert train & test == set()
    assert val & test == set()
    assert train | val | test == set(dataset.all_events)
    assert len(train) + len(val) + len(test) == len(dataset.all_events)


def test_split_preserves_per_user_time_order() -> None:
    """对每个用户，train 的行为时刻早于 val，val 早于 test。"""

    dataset = SyntheticDataGenerator(seed=9, n_events_per_user=20).generate()

    for user in dataset.users:
        uid = user.user_id
        train_ts = [e.timestamp for e in dataset.train_events if e.user_id == uid]
        val_ts = [e.timestamp for e in dataset.val_events if e.user_id == uid]
        test_ts = [e.timestamp for e in dataset.test_events if e.user_id == uid]
        # 默认参数（每用户 20 条）下三段都应非空
        assert train_ts and val_ts and test_ts
        assert max(train_ts) < min(val_ts)
        assert max(val_ts) < min(test_ts)


def test_events_reference_valid_boards_and_posts() -> None:
    """每条行为引用的板块合法；read 行为指向真实存在的帖子。"""

    dataset = SyntheticDataGenerator(seed=11).generate()
    board_ids = {board.board_id for board in dataset.boards}
    post_ids = {post.post_id for post in dataset.posts}

    for post in dataset.posts:
        assert post.board_id in board_ids

    for event in dataset.all_events:
        assert event.board_id in board_ids
        assert event.event_type in ("search", "read")
        if event.event_type == "read":
            assert event.target in post_ids
        else:
            assert event.target  # search query 文本非空
