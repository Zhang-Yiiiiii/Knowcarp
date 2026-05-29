"""Tests for hybrid conversation search ranking."""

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
    """Deterministic encoder used to verify semantic ranking behavior."""

    def encode(self, texts):
        vectors = [self._encode_one(text) for text in texts]
        return np.asarray(vectors, dtype=np.float32)

    @property
    def dimension(self) -> int:
        return 3

    def _encode_one(self, text: str) -> tuple[float, float, float]:
        normalized = text.strip()
        if any(token in normalized for token in ("问候", "你好", "您好", "打招呼")):
            return (1.0, 0.0, 0.0)
        if "图书馆" in normalized:
            return (0.0, 1.0, 0.0)
        return (0.0, 0.0, 1.0)


@pytest.fixture
def store(tmp_path: Path) -> ConversationStore:
    """Use one isolated SQLite database per test."""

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


def test_conversation_search_matches_message_content_keywords(store) -> None:
    """Keyword search should cover persisted message content, not only summaries."""

    base = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_content="请问 C10 221 的宿舍长是谁？",
        when=base,
        title="宿舍信息咨询",
        assistant_content="我来帮你查宿舍信息。",
    )
    _save_turn(
        store,
        conversation_id="c2",
        user_content="图书馆几点关门？",
        when=base + timedelta(minutes=1),
        title="图书馆关门时间",
        assistant_content="图书馆借阅区工作日开放到 22:00。",
    )
    service = ConversationSearchService(store, encoder=_FakeEncoder())

    result = service.list_conversations(user_id="u1", limit=10, query="宿舍长")

    assert [item.conversation_id for item in result.items] == ["c1"]


def test_conversation_search_supports_semantic_matches(store) -> None:
    """Semantic reranking should match greeting intent beyond exact substring hits."""

    base = datetime(2026, 5, 22, tzinfo=timezone.utc)
    _save_turn(
        store,
        conversation_id="c1",
        user_content="你好",
        when=base,
        title="与用户进行问候",
        assistant_content="你好，请问有什么可以帮你？",
    )
    _save_turn(
        store,
        conversation_id="c2",
        user_content="图书馆几点关门？",
        when=base + timedelta(minutes=1),
        title="图书馆关门时间",
        assistant_content="图书馆借阅区工作日开放到 22:00。",
    )
    service = ConversationSearchService(store, encoder=_FakeEncoder())

    result = service.list_conversations(user_id="u1", limit=10, query="问候语")

    assert [item.conversation_id for item in result.items] == ["c1"]
