"""LLM 排行榜流水线集成测试。

用 in-memory SQLite + FakeLLMClient 验证端到端：raw messages → snapshot。
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.llm.llm_client import FakeLLMClient
from app.persistence.conversation_store import ConversationStore
from app.persistence.snapshot_store import SnapshotStore
from app.reco.pii import PiiJudgment
from app.reco.pipeline_llm import LeaderboardPipeline
from app.reco.tag_cluster import TagJudgment
from app.reco.title import TitleResult


FIXED_NOW = datetime(2026, 5, 23, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def stores(tmp_path):
    """共享同一个临时 SQLite 文件供两个 store 用，避免污染本机数据库。"""

    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return ConversationStore(config=config), SnapshotStore(config=config)


def _save_message(
    store: ConversationStore,
    *,
    conv: str,
    content: str,
    when: datetime,
) -> None:
    store.save_turn(
        conversation_id=conv,
        user_id="u1",
        knowledge_base_id="kb",
        user_message_id=f"m-{conv}-u",
        user_content=content,
        user_created_at=when,
        assistant_message_id=f"m-{conv}-a",
        assistant_content="(ans)",
        assistant_created_at=when + timedelta(seconds=1),
        mode="rag+llm",
        sources=[],
    )


def test_pipeline_filters_garbage_and_pii_and_writes_snapshot(stores):
    """完整端到端：sanitize 滤掉垃圾，PII 滤掉隐私，剩下的聚类生成标题写快照。"""

    conv_store, snap_store = stores
    when = FIXED_NOW - timedelta(hours=2)

    _save_message(conv_store, conv="c1", content="MK_CLOSE 图书馆几点关门？", when=when)
    _save_message(conv_store, conv="c2", content="MK_CLOSE 图书馆什么时候关门", when=when)
    _save_message(conv_store, conv="c3", content="MK_PII 张三的手机号", when=when)
    _save_message(conv_store, conv="c4", content="测试", when=when)  # 垃圾，会被 sanitize 滤
    _save_message(conv_store, conv="c5", content="MK_DINE 食堂菜价怎么样", when=when)

    llm = FakeLLMClient(
        {
            # PII 阶段
            "MK_CLOSE": PiiJudgment(is_pii=False),
            "MK_PII": PiiJudgment(is_pii=True, reason="含人名+电话"),
            "MK_DINE": PiiJudgment(is_pii=False),
        },
        default=PiiJudgment(is_pii=False),
    )
    # PII 调用后接打标，需要把 schema 对应的响应也准备好——
    # 这里改用更细的 client：按 schema 选不同响应。
    # 简化做法：直接 Fake 一个分流的 client。

    class _MultiSchemaClient:
        def __init__(self):
            self.calls = []

        def invoke_json(self, *, prompt, schema):
            self.calls.append(schema.__name__)
            if schema.__name__ == "PiiJudgment":
                if "MK_PII" in prompt:
                    return PiiJudgment(is_pii=True)
                return PiiJudgment(is_pii=False)
            if schema.__name__ == "TagJudgment":
                if "MK_CLOSE" in prompt:
                    return TagJudgment(entity="图书馆", event="关门时间")
                if "MK_DINE" in prompt:
                    return TagJudgment(entity="食堂", event="菜价")
                return TagJudgment(entity="通用", event="其它")
            if schema.__name__ == "TitleResult":
                # 用 "实体：X" 精确匹配，避开 prompt 模板里举例的 "图书馆" 污染
                if "实体：图书馆" in prompt:
                    return TitleResult(title="图书馆几点关门", source="selected")
                if "实体：食堂" in prompt:
                    return TitleResult(title="食堂菜价", source="rewritten")
                return TitleResult(title="占位标题", source="selected")
            raise AssertionError(f"unexpected schema {schema.__name__}")

    pipeline = LeaderboardPipeline(
        llm=_MultiSchemaClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: FIXED_NOW,
    )
    metrics = pipeline.compute(window="daily", limit=10)

    assert metrics.raw_count == 5
    assert metrics.sanitized_count == 4  # "测试" 被滤
    assert metrics.non_pii_count == 3  # 张三的手机号被滤
    assert metrics.cluster_count == 2  # 图书馆关门(2 条合并) + 食堂菜价
    assert metrics.items_count == 2

    snapshot = snap_store.load("daily")
    assert snapshot is not None
    assert snapshot.window == "daily"
    assert snapshot.data_source == "real"
    assert len(snapshot.items) == 2
    titles = {item.representative for item in snapshot.items}
    assert titles == {"图书馆几点关门", "食堂菜价"}

    # 图书馆簇 count=2（两条不同措辞合并），食堂 count=1
    by_title = {item.representative: item for item in snapshot.items}
    assert by_title["图书馆几点关门"].count == 2
    assert by_title["食堂菜价"].count == 1


def test_pipeline_empty_input_writes_empty_snapshot(stores):
    """没数据时仍写一个空快照（前端不要拿到 404）。"""

    conv_store, snap_store = stores

    pipeline = LeaderboardPipeline(
        llm=FakeLLMClient(default=PiiJudgment(is_pii=False)),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: FIXED_NOW,
    )
    metrics = pipeline.compute(window="daily", limit=10)
    assert metrics.items_count == 0

    snapshot = snap_store.load("daily")
    assert snapshot is not None
    assert snapshot.items == ()


def test_snapshot_save_overwrites_existing_same_window(stores):
    """对同一 window 重复 save，只保留最新一次。"""

    _, snap_store = stores
    from app.persistence.snapshot_store import SavedSnapshot

    snap_v1 = SavedSnapshot(
        window="daily",
        computed_at=FIXED_NOW - timedelta(hours=2),
        prompt_version="v1",
        source_message_count=1,
        data_source="real",
        items=(),
    )
    snap_store.save(snap_v1)

    snap_v2 = SavedSnapshot(
        window="daily",
        computed_at=FIXED_NOW,
        prompt_version="v1",
        source_message_count=5,
        data_source="real",
        items=(),
    )
    snap_store.save(snap_v2)

    loaded = snap_store.load("daily")
    assert loaded is not None
    assert loaded.source_message_count == 5
    assert loaded.computed_at == FIXED_NOW


def test_snapshot_load_missing_window_returns_none(stores):
    """没存过的 window 返回 None。"""

    _, snap_store = stores
    assert snap_store.load("weekly") is None
