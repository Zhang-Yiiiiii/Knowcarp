"""LLM 全链路降级测试。

模拟 LLM 完全不可用（每次调用都抛非 LLMResponseError 的异常，例如网络错误），
验证 pipeline 不崩溃、写空快照，endpoint 不会 500。
"""

from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.llm.llm_client import LLMClient
from app.persistence.conversation_store import ConversationStore
from app.persistence.snapshot_store import SnapshotStore
from app.reco.pipeline_llm import LeaderboardPipeline


class _AlwaysFailingClient(LLMClient):
    """模拟 LLM endpoint 完全不可达。"""

    def invoke_json(self, *, prompt, schema):
        raise ConnectionError("LLM endpoint unreachable")


@pytest.fixture
def stores(tmp_path):
    config = global_settings.model_copy(
        update={"app_sqlite_path": tmp_path / "app.sqlite3"}
    )
    return ConversationStore(config=config), SnapshotStore(config=config)


def _save_msg(store, *, conv, content, when):
    from datetime import timedelta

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


def test_pipeline_survives_total_llm_outage(stores):
    """LLM 全部抛 ConnectionError 时 pipeline 不崩溃，写空 items 快照。"""

    conv_store, snap_store = stores
    when = datetime(2026, 5, 23, 10, 0, 0, tzinfo=timezone.utc)
    _save_msg(conv_store, conv="c1", content="图书馆几点关门？", when=when)
    _save_msg(conv_store, conv="c2", content="食堂菜价怎么样", when=when)

    pipeline = LeaderboardPipeline(
        llm=_AlwaysFailingClient(),
        conversation_store=conv_store,
        snapshot_store=snap_store,
        clock=lambda: when,
    )
    # 关键断言：不抛异常
    metrics = pipeline.compute(window="daily", limit=10)

    # raw_count 正常，但 PII 阶段全部被保守丢弃 → 后续为空
    assert metrics.raw_count == 2
    assert metrics.non_pii_count == 0
    assert metrics.cluster_count == 0
    assert metrics.items_count == 0

    # 快照仍被写入（前端不会拿到 404）
    snapshot = snap_store.load("daily")
    assert snapshot is not None
    assert snapshot.items == ()
