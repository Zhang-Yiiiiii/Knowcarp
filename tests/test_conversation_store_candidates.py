"""Tests for conversation store search candidate retrieval functionality."""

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
    """Create isolated SQLite database for each test."""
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
    title: str,
    assistant_content: str = "(answer)",
) -> None:
    """Helper to save a conversation turn."""
    store.save_turn(
        conversation_id=conversation_id,
        user_id="u1",
        knowledge_base_id="kb",
        user_message_id=f"m-{conversation_id}-u",
        user_content=user_content,
        user_created_at=when,
        assistant_message_id=f"m-{conversation_id}-a",
        assistant_content=assistant_content,
        assistant_created_at=when + timedelta(seconds=1),
        mode="rag+llm",
        sources=[],
        title=title,
    )


def test_list_conversation_search_candidates_returns_correct_structure(
    store,
) -> None:
    """Verify search candidates include summary and message contents."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    _save_turn(
        store,
        conversation_id="c1",
        user_content="食堂几点开门？",
        when=base,
        title="食堂营业时间",
        assistant_content="食堂早上7点开门。",
    )

    candidates = store.list_conversation_search_candidates(user_id="u1", limit=10)

    assert len(candidates) == 1
    candidate = candidates[0]

    # Verify summary structure
    assert candidate.summary.conversation_id == "c1"
    assert candidate.summary.title == "食堂营业时间"
    assert candidate.summary.user_id == "u1"

    # Verify message contents are present
    assert len(candidate.message_contents) > 0
    assert "食堂几点开门？" in candidate.message_contents
    assert "食堂早上7点开门。" in candidate.message_contents


def test_list_conversation_search_candidates_includes_all_messages(
    store,
) -> None:
    """Verify multi-turn conversations include all messages in candidates."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # First turn
    _save_turn(
        store,
        conversation_id="c1",
        user_content="食堂几点开门？",
        when=base,
        title="食堂营业时间",
        assistant_content="食堂早上7点开门。",
    )

    # Second turn (same conversation)
    store.save_turn(
        conversation_id="c1",
        user_id="u1",
        knowledge_base_id="kb",
        user_message_id="m-c1-u2",
        user_content="中午呢？",
        user_created_at=base + timedelta(minutes=1),
        assistant_message_id="m-c1-a2",
        assistant_content="中午11:30到13:30营业。",
        assistant_created_at=base + timedelta(minutes=1, seconds=1),
        mode="rag+llm",
        sources=[],
        title=None,  # Follow-up turn, no new title
    )

    candidates = store.list_conversation_search_candidates(user_id="u1", limit=10)

    assert len(candidates) == 1
    candidate = candidates[0]

    # Should include all 4 messages (2 user + 2 assistant)
    assert len(candidate.message_contents) == 4
    assert "食堂几点开门？" in candidate.message_contents
    assert "食堂早上7点开门。" in candidate.message_contents
    assert "中午呢？" in candidate.message_contents
    assert "中午11:30到13:30营业。" in candidate.message_contents


def test_list_conversation_search_candidates_orders_by_recency(
    store,
) -> None:
    """Verify candidates are ordered by last message time descending."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    _save_turn(
        store,
        conversation_id="c1",
        user_content="问题1",
        when=base,
        title="会话1",
    )
    _save_turn(
        store,
        conversation_id="c2",
        user_content="问题2",
        when=base + timedelta(minutes=10),
        title="会话2",
    )
    _save_turn(
        store,
        conversation_id="c3",
        user_content="问题3",
        when=base + timedelta(minutes=5),
        title="会话3",
    )

    candidates = store.list_conversation_search_candidates(user_id="u1", limit=10)

    # Should be ordered c2 (newest), c3, c1 (oldest)
    assert len(candidates) == 3
    assert candidates[0].summary.conversation_id == "c2"
    assert candidates[1].summary.conversation_id == "c3"
    assert candidates[2].summary.conversation_id == "c1"


def test_list_conversation_search_candidates_respects_limit(store) -> None:
    """Verify limit parameter controls number of candidates returned."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # Create 20 conversations
    for i in range(20):
        _save_turn(
            store,
            conversation_id=f"c{i}",
            user_content=f"问题 {i}",
            when=base + timedelta(minutes=i),
            title=f"会话 {i}",
        )

    # Request only 5 most recent
    candidates = store.list_conversation_search_candidates(user_id="u1", limit=5)

    assert len(candidates) == 5
    # Should be the 5 most recent (c19, c18, c17, c16, c15)
    conversation_ids = [c.summary.conversation_id for c in candidates]
    assert conversation_ids == ["c19", "c18", "c17", "c16", "c15"]


def test_list_conversation_search_candidates_filters_by_user_id(
    store,
) -> None:
    """Verify candidates are filtered by user_id."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # User u1 conversations
    store.save_turn(
        conversation_id="c1",
        user_id="u1",
        knowledge_base_id="kb",
        user_message_id="m-c1-u",
        user_content="用户1的问题",
        user_created_at=base,
        assistant_message_id="m-c1-a",
        assistant_content="回答",
        assistant_created_at=base + timedelta(seconds=1),
        mode="rag+llm",
        sources=[],
        title="用户1会话",
    )

    # User u2 conversations
    store.save_turn(
        conversation_id="c2",
        user_id="u2",
        knowledge_base_id="kb",
        user_message_id="m-c2-u",
        user_content="用户2的问题",
        user_created_at=base + timedelta(minutes=1),
        assistant_message_id="m-c2-a",
        assistant_content="回答",
        assistant_created_at=base + timedelta(minutes=1, seconds=1),
        mode="rag+llm",
        sources=[],
        title="用户2会话",
    )

    candidates_u1 = store.list_conversation_search_candidates(user_id="u1", limit=10)
    candidates_u2 = store.list_conversation_search_candidates(user_id="u2", limit=10)

    assert len(candidates_u1) == 1
    assert candidates_u1[0].summary.conversation_id == "c1"

    assert len(candidates_u2) == 1
    assert candidates_u2[0].summary.conversation_id == "c2"


def test_list_conversation_search_candidates_handles_empty_results(
    store,
) -> None:
    """Verify graceful handling when no conversations exist for user."""
    candidates = store.list_conversation_search_candidates(
        user_id="nonexistent", limit=10
    )

    assert candidates == []


def test_list_conversation_search_candidates_message_contents_is_tuple(
    store,
) -> None:
    """Verify message_contents is returned as an immutable tuple."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    _save_turn(
        store,
        conversation_id="c1",
        user_content="测试问题",
        when=base,
        title="测试会话",
        assistant_content="测试回答",
    )

    candidates = store.list_conversation_search_candidates(user_id="u1", limit=10)

    assert len(candidates) == 1
    # Should be tuple, not list
    assert isinstance(candidates[0].message_contents, tuple)
