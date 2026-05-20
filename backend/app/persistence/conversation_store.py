"""SQLite-backed persistence for chat conversations and message history."""

from __future__ import annotations

from datetime import datetime
import json
from sqlite3 import Connection, Row, connect

from app.config import Settings, settings
from app.models.schemas import (
    ConversationListResponse,
    ConversationMessage,
    ConversationMessagesResponse,
    ConversationSummary,
    SourceSnippet,
)


class ConversationStore:
    """Persist chat conversations in the application SQLite database."""

    def __init__(self, config: Settings = settings) -> None:
        """Store the runtime configuration used by the persistence layer."""

        self._config = config
        self._schema_ready = False

    def save_turn(
        self,
        *,
        conversation_id: str,
        user_id: str | None,
        knowledge_base_id: str,
        user_message_id: str,
        user_content: str,
        assistant_message_id: str,
        assistant_content: str,
        assistant_created_at: datetime,
        mode: str,
        sources: list[SourceSnippet],
    ) -> None:
        """Persist one complete user/assistant turn into SQLite."""

        self._ensure_schema()
        created_at = assistant_created_at.isoformat()
        title = self._truncate_text(user_content, limit=80)
        preview = self._truncate_text(assistant_content, limit=120)
        sources_json = json.dumps(
            [source.model_dump(mode="json") for source in sources],
            ensure_ascii=False,
        )

        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO conversations (
                    conversation_id,
                    user_id,
                    knowledge_base_id,
                    title,
                    created_at,
                    updated_at,
                    last_message_at,
                    last_message_preview,
                    message_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    user_id = COALESCE(excluded.user_id, conversations.user_id),
                    knowledge_base_id = excluded.knowledge_base_id,
                    updated_at = excluded.updated_at,
                    last_message_at = excluded.last_message_at,
                    last_message_preview = excluded.last_message_preview
                """,
                (
                    conversation_id,
                    user_id,
                    knowledge_base_id,
                    title,
                    created_at,
                    created_at,
                    created_at,
                    preview,
                ),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO messages (
                    message_id,
                    conversation_id,
                    role,
                    content,
                    created_at,
                    parent_message_id,
                    mode,
                    sources_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_message_id,
                    conversation_id,
                    "user",
                    user_content,
                    created_at,
                    None,
                    None,
                    "[]",
                ),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO messages (
                    message_id,
                    conversation_id,
                    role,
                    content,
                    created_at,
                    parent_message_id,
                    mode,
                    sources_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assistant_message_id,
                    conversation_id,
                    "assistant",
                    assistant_content,
                    created_at,
                    user_message_id,
                    mode,
                    sources_json,
                ),
            )
            row = connection.execute(
                """
                SELECT COUNT(*) AS message_count
                FROM messages
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()
            message_count = int(row["message_count"] if row is not None else 0)
            connection.execute(
                """
                UPDATE conversations
                SET message_count = ?,
                    updated_at = ?,
                    last_message_at = ?,
                    last_message_preview = ?
                WHERE conversation_id = ?
                """,
                (
                    message_count,
                    created_at,
                    created_at,
                    preview,
                    conversation_id,
                ),
            )

    def list_conversations(
        self,
        *,
        user_id: str | None = None,
        limit: int = 20,
    ) -> ConversationListResponse:
        """Return persisted conversations ordered by latest activity."""

        self._ensure_schema()
        query = (
            """
            SELECT conversation_id, user_id, knowledge_base_id, title,
                   created_at, updated_at, last_message_at,
                   last_message_preview, message_count
            FROM conversations
            """
        )
        parameters: tuple[object, ...]
        if user_id:
            query += " WHERE user_id = ?"
            parameters = (user_id, limit)
            query += " ORDER BY last_message_at DESC LIMIT ?"
        else:
            parameters = (limit,)
            query += " ORDER BY last_message_at DESC LIMIT ?"

        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()

        return ConversationListResponse(
            items=[self._row_to_summary(row) for row in rows]
        )

    def get_conversation_messages(
        self,
        conversation_id: str,
    ) -> ConversationMessagesResponse | None:
        """Return one persisted conversation and its full message history."""

        self._ensure_schema()
        with self._connect() as connection:
            conversation_row = connection.execute(
                """
                SELECT conversation_id, user_id, knowledge_base_id, title,
                       created_at, updated_at
                FROM conversations
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()
            if conversation_row is None:
                return None

            message_rows = connection.execute(
                """
                SELECT message_id, role, content, created_at,
                       parent_message_id, mode, sources_json
                FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (conversation_id,),
            ).fetchall()

        return ConversationMessagesResponse(
            conversation_id=str(conversation_row["conversation_id"]),
            user_id=conversation_row["user_id"],
            knowledge_base_id=str(conversation_row["knowledge_base_id"]),
            title=str(conversation_row["title"]),
            created_at=conversation_row["created_at"],
            updated_at=conversation_row["updated_at"],
            messages=[self._row_to_message(row) for row in message_rows],
        )

    def _ensure_schema(self) -> None:
        """Create the required SQLite schema once per process."""

        if self._schema_ready:
            return

        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    user_id TEXT,
                    knowledge_base_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_message_at TEXT NOT NULL,
                    last_message_preview TEXT NOT NULL,
                    message_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS messages (
                    message_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    parent_message_id TEXT,
                    mode TEXT,
                    sources_json TEXT NOT NULL DEFAULT '[]',
                    FOREIGN KEY(conversation_id)
                        REFERENCES conversations(conversation_id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conversation_created_at
                ON messages(conversation_id, created_at);

                CREATE INDEX IF NOT EXISTS idx_conversations_last_message_at
                ON conversations(last_message_at DESC);
                """
            )

        self._schema_ready = True

    def _connect(self) -> Connection:
        """Create one SQLite connection with the expected row shape."""

        database_path = self._config.app_sqlite_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect(database_path)
        connection.row_factory = Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _row_to_summary(self, row: Row) -> ConversationSummary:
        """Convert one SQLite row into a conversation summary."""

        return ConversationSummary(
            conversation_id=str(row["conversation_id"]),
            user_id=row["user_id"],
            knowledge_base_id=str(row["knowledge_base_id"]),
            title=str(row["title"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_message_at=row["last_message_at"],
            last_message_preview=str(row["last_message_preview"]),
            message_count=int(row["message_count"]),
        )

    def _row_to_message(self, row: Row) -> ConversationMessage:
        """Convert one SQLite row into a persisted conversation message."""

        raw_sources = row["sources_json"] or "[]"
        source_items = json.loads(raw_sources)
        return ConversationMessage(
            message_id=str(row["message_id"]),
            role=str(row["role"]),
            content=str(row["content"]),
            created_at=row["created_at"],
            parent_message_id=row["parent_message_id"],
            mode=row["mode"],
            sources=[SourceSnippet(**item) for item in source_items],
        )

    def _truncate_text(self, text: str, limit: int) -> str:
        """Collapse whitespace and shorten stored text previews."""

        compact = " ".join(text.split())
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3] + "..."


conversation_store = ConversationStore()