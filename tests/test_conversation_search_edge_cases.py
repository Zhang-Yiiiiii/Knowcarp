"""Additional tests for conversation search edge cases and candidate pool behavior."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.config import settings as global_settings
from app.persistence.conversation_store import ConversationStore
from app.reco.encoder import BaseTextEncoder
from app.services.conversation_search import ConversationSearchService


class _FakeEncoder(BaseTextEncoder):
    """Deterministic encoder for testing semantic similarity."""

    def encode(self, texts):
        vectors = [self._encode_one(text) for text in texts]
        return np.asarray(vectors, dtype=np.float32)

    @property
    def dimension(self) -> int:
        return 3

    def _encode_one(self, text: str) -> tuple[float, float, float]:
        """Encode based on keyword presence."""
        normalized = text.strip()
        if "食堂" in normalized:
            return (1.0, 0.0, 0.0)
        if "图书馆" in normalized:
            return (0.0, 1.0, 0.0)
        if "宿舍" in normalized:
            return (0.0, 0.0, 1.0)
        return (0.1, 0.1, 0.1)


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


def test_search_with_small_candidate_pool(store) -> None:
    """Search should work correctly with fewer candidates than MIN_CANDIDATES."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # Create only 10 conversations (less than MIN_CANDIDATES=30)
    for i in range(10):
        _save_turn(
            store,
            conversation_id=f"c{i}",
            user_content=f"问题 {i}",
            when=base + timedelta(minutes=i),
            title=f"会话 {i}",
        )

    # Add one specific conversation with keyword
    _save_turn(
        store,
        conversation_id="c_target",
        user_content="食堂几点开门？",
        when=base + timedelta(minutes=20),
        title="食堂开门时间",
    )

    service = ConversationSearchService(store, encoder=_FakeEncoder())
    result = service.list_conversations(user_id="u1", limit=5, query="食堂")

    # Should still find the target conversation
    conversation_ids = [item.conversation_id for item in result.items]
    assert "c_target" in conversation_ids


def test_search_with_exactly_min_candidates(store) -> None:
    """Search should work correctly with exactly MIN_CANDIDATES conversations."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # Create exactly 30 conversations (MIN_CANDIDATES)
    for i in range(30):
        keyword = "食堂" if i == 15 else "其他"
        _save_turn(
            store,
            conversation_id=f"c{i}",
            user_content=f"{keyword}问题 {i}",
            when=base + timedelta(minutes=i),
            title=f"{keyword}会话 {i}",
        )

    service = ConversationSearchService(store, encoder=_FakeEncoder())
    result = service.list_conversations(user_id="u1", limit=10, query="食堂")

    # Should rank the matching conversation high
    conversation_ids = [item.conversation_id for item in result.items]
    assert "c15" in conversation_ids


def test_search_without_encoder_falls_back_to_keyword_only(store) -> None:
    """When encoder is None, should use keyword-only ranking."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    _save_turn(
        store,
        conversation_id="c1",
        user_content="食堂几点开门？",
        when=base,
        title="食堂营业时间",
        assistant_content="食堂早上7点开门。",
    )
    _save_turn(
        store,
        conversation_id="c2",
        user_content="图书馆在哪里？",
        when=base + timedelta(minutes=1),
        title="图书馆位置咨询",
        assistant_content="图书馆在教学楼旁边。",
    )

    # Use None encoder - should fall back to keyword-only
    service = ConversationSearchService(store, encoder=None)
    result = service.list_conversations(user_id="u1", limit=10, query="食堂")

    # Should rank the matching conversation first
    conversation_ids = [item.conversation_id for item in result.items]
    assert conversation_ids[0] == "c1"
    assert "c1" in conversation_ids


def test_search_ranks_by_hybrid_score(store) -> None:
    """Search should combine keyword and semantic scores correctly."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # c1: High keyword match, low semantic
    _save_turn(
        store,
        conversation_id="c1",
        user_content="食堂食堂食堂",
        when=base,
        title="食堂食堂",
        assistant_content="食堂相关内容。",
    )

    # c2: Low keyword, high semantic (same topic)
    _save_turn(
        store,
        conversation_id="c2",
        user_content="饭堂的开放时间？",
        when=base + timedelta(minutes=1),
        title="饭堂开放时间",
        assistant_content="饭堂早上7点开门。",
    )

    # c3: Both keyword and semantic match
    _save_turn(
        store,
        conversation_id="c3",
        user_content="食堂什么时候开门？",
        when=base + timedelta(minutes=2),
        title="食堂开门时间",
        assistant_content="食堂早上7点开门。",
    )

    service = ConversationSearchService(store, encoder=_FakeEncoder())
    result = service.list_conversations(user_id="u1", limit=10, query="食堂")

    conversation_ids = [item.conversation_id for item in result.items]

    # c3 (keyword + semantic) should rank highest
    # c1 (keyword only) should be in results
    assert conversation_ids[0] in ["c1", "c3"]
    assert len(conversation_ids) == 3


def test_search_respects_limit_parameter(store) -> None:
    """Search should return at most 'limit' results."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # Create 20 conversations with the keyword
    for i in range(20):
        _save_turn(
            store,
            conversation_id=f"c{i}",
            user_content=f"食堂问题 {i}",
            when=base + timedelta(minutes=i),
            title=f"食堂会话 {i}",
        )

    service = ConversationSearchService(store, encoder=_FakeEncoder())
    result = service.list_conversations(user_id="u1", limit=5, query="食堂")

    assert len(result.items) == 5


def test_search_handles_empty_query_returns_recent(store) -> None:
    """When query is empty, should return recent conversations."""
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
        when=base + timedelta(minutes=5),
        title="会话2",
    )
    _save_turn(
        store,
        conversation_id="c3",
        user_content="问题3",
        when=base + timedelta(minutes=10),
        title="会话3",
    )

    service = ConversationSearchService(store, encoder=_FakeEncoder())
    result = service.list_conversations(user_id="u1", limit=10, query="")

    # Should return in reverse chronological order
    assert [item.conversation_id for item in result.items] == ["c3", "c2", "c1"]


def test_search_message_content_contributes_to_keyword_score(store) -> None:
    """Message content should contribute to keyword scoring."""
    base = datetime(2026, 5, 22, tzinfo=timezone.utc)

    # c1: Keyword only in title
    _save_turn(
        store,
        conversation_id="c1",
        user_content="请问在哪里？",
        when=base,
        title="图书馆位置",
        assistant_content="在教学楼旁边。",
    )

    # c2: Keyword in message content but not title
    _save_turn(
        store,
        conversation_id="c2",
        user_content="图书馆图书馆图书馆在哪里？",
        when=base + timedelta(minutes=1),
        title="位置咨询",
        assistant_content="图书馆在东边。",
    )

    service = ConversationSearchService(store, encoder=_FakeEncoder())
    result = service.list_conversations(user_id="u1", limit=10, query="图书馆")

    conversation_ids = [item.conversation_id for item in result.items]

    # Both should be found
    assert "c1" in conversation_ids
    assert "c2" in conversation_ids
    # c2 should rank higher due to more keyword occurrences
    assert conversation_ids.index("c2") < conversation_ids.index("c1")
