"""ConversationStore.list_recent_user_messages 测试。

直接跑 SQL 不用 Fake：使用 tmp_path 隔离每个测试的 SQLite 文件。
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.persistence.conversation_store import ConversationStore


@pytest.fixture
def store(tmp_path: Path) -> ConversationStore:
    """每个测试用一个独立的临时 SQLite 库。

    通过 model_copy 覆盖 SQLite 路径——避免 validation_alias 阻挡字段名传参，
    也避免触碰真实的 ``data/state/`` 目录。
    """

    config = global_settings.model_copy(
        update={
            "app_sqlite_path": tmp_path / "app.sqlite3",
            "checkpoint_sqlite_path": tmp_path / "checkpoint.sqlite3",
        }
    )
    return ConversationStore(config=config)


def _save_turn(
    store: ConversationStore,
    *,
    conversation_id: str,
    user_content: str,
    when: datetime,
    user_id: str = "u1",
    user_message_id: str | None = None,
    assistant_message_id: str | None = None,
    title: str | None = None,
) -> None:
    """便捷写入一条 user/assistant turn。"""

    store.save_turn(
        conversation_id=conversation_id,
        user_id=user_id,
        knowledge_base_id="kb",
        user_message_id=user_message_id or f"m-{conversation_id}-u",
        user_content=user_content,
        user_created_at=when,
        assistant_message_id=assistant_message_id or f"m-{conversation_id}-a",
        assistant_content="(answer)",
        assistant_created_at=when + timedelta(seconds=1),
        mode="rag+llm",
        sources=[],
        title=title,
    )


def test_empty_db_returns_empty_list(store):
    """空库返回空列表。"""

    since = datetime(2026, 5, 1, tzinfo=timezone.utc)
    assert store.list_recent_user_messages(since) == []


def test_returns_only_user_role(store):
    """只返回 role='user' 的消息内容，不返回 assistant 应答。"""

    when = datetime(2026, 5, 22, 12, 0, tzinfo=timezone.utc)
    _save_turn(store, conversation_id="c1", user_content="图书馆几点关门？", when=when)
    since = when - timedelta(days=1)
    result = store.list_recent_user_messages(since)
    assert result == ["图书馆几点关门？"]
    assert "(answer)" not in result


def test_filters_by_since_timestamp(store):
    """早于 since 的消息应被过滤掉。"""

    old = datetime(2026, 5, 1, tzinfo=timezone.utc)
    new = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(store, conversation_id="c1", user_content="老问题", when=old)
    _save_turn(store, conversation_id="c2", user_content="新问题", when=new)

    since = datetime(2026, 5, 10, tzinfo=timezone.utc)
    result = store.list_recent_user_messages(since)
    assert result == ["新问题"]


def test_returns_in_ascending_time_order(store):
    """返回结果按 created_at 升序。"""

    base = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c-late",
        user_content="后问的",
        when=base + timedelta(hours=2),
    )
    _save_turn(
        store,
        conversation_id="c-mid",
        user_content="中间问的",
        when=base + timedelta(hours=1),
    )
    _save_turn(store, conversation_id="c-early", user_content="先问的", when=base)

    result = store.list_recent_user_messages(base - timedelta(days=1))
    assert result == ["先问的", "中间问的", "后问的"]


def test_includes_duplicate_messages(store):
    """同一内容被多个用户/会话问到时，每条都返回（聚类层依赖频次）。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(store, conversation_id="c1", user_content="食堂几点关？", when=when)
    _save_turn(
        store,
        conversation_id="c2",
        user_content="食堂几点关？",
        when=when + timedelta(minutes=1),
    )
    _save_turn(
        store,
        conversation_id="c3",
        user_content="食堂几点关？",
        when=when + timedelta(minutes=2),
    )

    result = store.list_recent_user_messages(when - timedelta(days=1))
    assert result.count("食堂几点关？") == 3


def test_list_conversations_filters_by_user_and_query(store):
    """会话列表支持按 user_id 和关键词联合过滤。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_id="u1",
        user_content="图书馆几点关门？",
        when=when,
    )
    _save_turn(
        store,
        conversation_id="c2",
        user_id="u1",
        user_content="食堂几点关门？",
        when=when + timedelta(minutes=1),
    )
    _save_turn(
        store,
        conversation_id="c3",
        user_id="u2",
        user_content="图书馆可以借伞吗？",
        when=when + timedelta(minutes=2),
    )

    result = store.list_conversations(user_id="u1", limit=10, query="图书馆")

    assert [item.conversation_id for item in result.items] == ["c1"]


def test_blank_query_falls_back_to_regular_list(store):
    """空白搜索串应退化为普通会话列表，而不是过滤掉所有结果。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(store, conversation_id="c1", user_content="先问的", when=when)
    _save_turn(
        store,
        conversation_id="c2",
        user_content="后问的",
        when=when + timedelta(minutes=1),
    )

    result = store.list_conversations(user_id="u1", limit=10, query="   ")

    assert [item.conversation_id for item in result.items] == ["c2", "c1"]


def test_save_turn_uses_explicit_title_for_new_conversation(store):
    """首轮写入时若显式提供 title，应优先持久化该标题。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_content="请问图书馆几点关门？",
        when=when,
        title="图书馆关门时间",
    )

    result = store.list_conversations(user_id="u1", limit=10)
    detail = store.get_conversation_messages("c1", user_id="u1")

    assert result.items[0].title == "图书馆关门时间"
    assert detail is not None
    assert detail.title == "图书馆关门时间"


def test_save_turn_keeps_original_title_for_follow_up_turns(store):
    """后续 turn 即使传入新 title，也不应覆盖已存在的会话标题。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_content="请问图书馆几点关门？",
        when=when,
        title="图书馆关门时间",
        user_message_id="m-c1-u-1",
        assistant_message_id="m-c1-a-1",
    )
    _save_turn(
        store,
        conversation_id="c1",
        user_content="那周末开放到几点？",
        when=when + timedelta(minutes=1),
        title="周末开放时间",
        user_message_id="m-c1-u-2",
        assistant_message_id="m-c1-a-2",
    )

    result = store.list_conversations(user_id="u1", limit=10)
    detail = store.get_conversation_messages("c1", user_id="u1")

    assert result.items[0].title == "图书馆关门时间"
    assert detail is not None
    assert detail.title == "图书馆关门时间"


def test_get_conversation_messages_filters_by_user_id(store):
    """会话详情读取应遵循与列表一致的 user_id 过滤。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_id="u1",
        user_content="图书馆几点关门？",
        when=when,
    )

    assert store.get_conversation_messages("c1", user_id="u1") is not None
    assert store.get_conversation_messages("c1", user_id="other-user") is None


def test_delete_conversation_removes_messages_for_matching_user(store):
    """删除会话时应级联删除其消息。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_id="u1",
        user_content="图书馆几点关门？",
        when=when,
    )

    deleted = store.delete_conversation("c1", user_id="u1")

    assert deleted is True
    assert store.get_conversation_messages("c1", user_id="u1") is None


def test_delete_conversation_returns_false_for_other_user(store):
    """删除其他用户会话时应返回 False 且不动数据。"""

    when = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_id="u1",
        user_content="图书馆几点关门？",
        when=when,
    )

    deleted = store.delete_conversation("c1", user_id="other-user")

    assert deleted is False
    assert store.get_conversation_messages("c1", user_id="u1") is not None
