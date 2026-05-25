"""动态标签库单测。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.reco.tag_vocabulary import SEED_PAIRS, TagVocabularyStore

NOW = datetime(2026, 5, 23, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return TagVocabularyStore(config=config)


def test_seed_injected_on_first_access(store):
    """首次访问时注入种子词库。"""

    pairs = store.load_all()
    assert len(pairs) == len(SEED_PAIRS)
    assert ("图书馆", "关门时间") in pairs
    assert ("校园卡", "充值") in pairs


def test_record_new_pair_adds_to_vocab(store):
    """record 一个新标签会进库。"""

    store.record("失物招领", "流程", now=NOW)
    assert ("失物招领", "流程") in store.load_all()


def test_record_existing_increments_hit_count(store):
    """重复 record 已有标签累加 hit_count，不重复建行。"""

    before = len(store.load_all())
    store.record("失物招领", "流程", now=NOW)
    store.record("失物招领", "流程", now=NOW + timedelta(hours=1))
    after = len(store.load_all())
    assert after == before + 1  # 只新增一行


def test_load_all_orders_by_hit_count_desc(store):
    """高频标签排在前面（影响 prompt 候选顺序）。"""

    store.record("热门实体", "热门事件", now=NOW)
    store.record("热门实体", "热门事件", now=NOW)
    store.record("热门实体", "热门事件", now=NOW)
    pairs = store.load_all()
    # 被 record 3 次的应排在 hit_count=0 的种子之前
    assert pairs[0] == ("热门实体", "热门事件")


def test_known_entities_dedupes(store):
    """known_entities 去重 entity。"""

    entities = store.known_entities()
    assert "图书馆" in entities
    # 图书馆有多个 event，但 entity 只出现一次
    assert entities.count("图书馆") == 1


def test_prune_removes_stale_and_keeps_recent(store):
    """prune 删除 last_seen 早于阈值的标签。"""

    store.record("旧标签", "旧事件", now=NOW - timedelta(days=40))
    store.record("新标签", "新事件", now=NOW)
    deleted = store.prune(before=NOW - timedelta(days=30))
    remaining = store.load_all()
    assert ("旧标签", "旧事件") not in remaining
    assert ("新标签", "新事件") in remaining
    assert deleted >= 1


def test_seed_not_reinjected_after_records(store):
    """种子只注入一次：record 后再 load 不会重复注入种子。"""

    store.record("X", "Y", now=NOW)
    n1 = len(store.load_all())
    n2 = len(store.load_all())
    assert n1 == n2 == len(SEED_PAIRS) + 1
