"""聚合与排序单测（Phase 2-1 去重/衰减、2-3 阈值、3-1 平局）。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.reco.aggregation import (
    ScoredCluster,
    TaggedMessage,
    aggregate,
    dedupe_by_user,
)

NOW = datetime(2026, 5, 23, 12, 0, 0, tzinfo=timezone.utc)


def _msg(text, user, hours_ago, entity="图书馆", event="关门时间"):
    return TaggedMessage(
        cleaned_text=text,
        user_id=user,
        created_at=NOW - timedelta(hours=hours_ago),
        entity=entity,
        event=event,
    )


# ---------- 同人去重 ----------


def test_dedupe_same_user_same_text_collapses():
    """同一用户问同一问题多次 → 去重为一条（保留最新）。"""

    msgs = [
        _msg("图书馆几点关门", "u1", 5),
        _msg("图书馆几点关门", "u1", 2),
        _msg("图书馆几点关门", "u1", 1),
    ]
    deduped = dedupe_by_user(msgs)
    assert len(deduped) == 1
    assert deduped[0].created_at == NOW - timedelta(hours=1)  # 最新


def test_dedupe_different_users_kept_separately():
    """不同用户问同一问题 → 各自保留（这才是真热度）。"""

    msgs = [
        _msg("图书馆几点关门", "u1", 3),
        _msg("图书馆几点关门", "u2", 2),
        _msg("图书馆几点关门", "u3", 1),
    ]
    deduped = dedupe_by_user(msgs)
    assert len(deduped) == 3


def test_dedupe_anonymous_users_merged():
    """匿名用户(None)对同一问题合并为一条（保守防刷）。"""

    msgs = [
        _msg("图书馆几点关门", None, 3),
        _msg("图书馆几点关门", None, 1),
    ]
    deduped = dedupe_by_user(msgs)
    assert len(deduped) == 1


# ---------- 时间衰减 ----------


def test_recent_cluster_outranks_old_cluster_with_same_count():
    """count 相同时，最近活跃的簇排在前（时间衰减）。"""

    msgs = [
        # 旧话题：2 人问，但都是 48h 前
        _msg("图书馆几点关门", "u1", 48, entity="图书馆", event="关门时间"),
        _msg("图书馆几点关门", "u2", 47, entity="图书馆", event="关门时间"),
        # 新话题：2 人问，1h 前
        _msg("食堂几点开", "u3", 1, entity="食堂", event="开门时间"),
        _msg("食堂几点开", "u4", 0.5, entity="食堂", event="开门时间"),
    ]
    clusters = aggregate(msgs, now=NOW, half_life_hours=24, min_count=1)
    assert clusters[0].entity == "食堂"  # 新的排前面
    assert clusters[1].entity == "图书馆"
    assert clusters[0].score > clusters[1].score


def test_decay_reduces_score_below_raw_count():
    """有年龄的簇 score 应小于其原始 count（衰减生效）。"""

    msgs = [
        _msg("图书馆几点关门", "u1", 24),
        _msg("图书馆几点关门", "u2", 24),
    ]
    clusters = aggregate(msgs, now=NOW, half_life_hours=24, min_count=1)
    # 24h = 1 个半衰期 → decay≈0.5 → score≈1.0 < count=2
    assert clusters[0].count == 2
    assert clusters[0].score == pytest.approx(1.0, abs=0.05)


# ---------- 动态阈值 ----------


def test_threshold_filters_count_one_when_data_sufficient():
    """去重后总数 >= 10 时，只保留 count>=2 的簇。"""

    msgs = []
    # 一个 count=3 的热簇
    for i, u in enumerate(["a", "b", "c"]):
        msgs.append(_msg("图书馆几点关门", u, i + 1, entity="图书馆", event="关门时间"))
    # 8 个各 count=1 的独立簇（凑够总数>=10 触发阈值）
    for i in range(8):
        msgs.append(_msg(f"杂项问题{i}", f"x{i}", i + 1, entity=f"E{i}", event="ev"))
    clusters = aggregate(msgs, now=NOW, half_life_hours=24)  # min_count=None→动态
    # 总去重数=11>=10 → 阈值=2 → 只剩热簇
    assert len(clusters) == 1
    assert clusters[0].entity == "图书馆"
    assert clusters[0].count == 3


def test_threshold_relaxed_when_data_scarce():
    """数据稀少（<10）时放宽到 count>=1，避免空榜。"""

    msgs = [
        _msg("图书馆几点关门", "u1", 1, entity="图书馆", event="关门时间"),
        _msg("食堂菜价", "u2", 1, entity="食堂", event="菜价"),
    ]
    clusters = aggregate(msgs, now=NOW, half_life_hours=24)
    assert len(clusters) == 2  # 都保留


def test_explicit_min_count_overrides_dynamic():
    """显式 min_count 覆盖动态判定。"""

    msgs = [_msg("图书馆几点关门", "u1", 1)]
    assert aggregate(msgs, now=NOW, half_life_hours=24, min_count=2) == []
    assert len(aggregate(msgs, now=NOW, half_life_hours=24, min_count=1)) == 1


# ---------- 平局排序 ----------


def test_tie_broken_by_latest_then_length():
    """score 相同（同 count 同年龄）时，按最新时间、再按最短文本长度排序。"""

    msgs = [
        # 两个簇 count 都=1，但活跃时间不同
        _msg("较早的问题啊", "u1", 5, entity="A", event="x"),
        _msg("较晚的问题", "u2", 1, entity="B", event="y"),
    ]
    clusters = aggregate(msgs, now=NOW, half_life_hours=1000, min_count=1)
    # half_life 很大 → 衰减几乎可忽略 → score 都≈1 → 看最新时间
    assert clusters[0].entity == "B"  # 更晚活跃排前


# ---------- 边界 ----------


def test_empty_input_returns_empty():
    assert aggregate([], now=NOW, half_life_hours=24) == []


def test_returns_scored_cluster_instances():
    msgs = [_msg("图书馆几点关门", "u1", 1)]
    clusters = aggregate(msgs, now=NOW, half_life_hours=24, min_count=1)
    assert isinstance(clusters[0], ScoredCluster)
    assert clusters[0].member_texts == ("图书馆几点关门",)
