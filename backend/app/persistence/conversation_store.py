"""SQLite-backed persistence for chat conversations and message history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from sqlite3 import Connection, Row, connect

from app.config import Settings, settings
from app.persistence.attachment_store import AttachmentStore
from app.models.schemas import (
    ConversationListResponse,
    ConversationMessage,
    ConversationMessagesResponse,
    ConversationSummary,
    SourceSnippet,
)
from app.utils.text_utils import truncate_text


@dataclass(frozen=True)
class RecentUserMessage:
    """一条用户提问及排行榜聚合所需的元数据。"""

    content: str
    user_id: str | None
    created_at: datetime


@dataclass(frozen=True)
class ConversationSearchCandidate:
    """One conversation summary plus message texts used for search ranking."""

    summary: ConversationSummary
    message_contents: tuple[str, ...]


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
        user_created_at: datetime,
        assistant_message_id: str,
        assistant_content: str,
        assistant_created_at: datetime,
        mode: str,
        sources: list[SourceSnippet],
        title: str | None = None,
        attachment_ids: list[str] | None = None,
        attachment_store_: AttachmentStore | None = None,
        attachment_user_id: str | None = None,
        attachment_linked_at: datetime | None = None,
    ) -> None:
        """Persist one complete user/assistant turn into SQLite."""

        self._ensure_schema()
        if attachment_ids:
            if attachment_store_ is None or attachment_linked_at is None:
                raise ValueError("持久化附件需要 attachment_store_ 和 attachment_linked_at。")

        with self._connect() as connection:
            self._save_turn_in_connection(
                connection,
                conversation_id=conversation_id,
                user_id=user_id,
                knowledge_base_id=knowledge_base_id,
                user_message_id=user_message_id,
                user_content=user_content,
                user_created_at=user_created_at,
                assistant_message_id=assistant_message_id,
                assistant_content=assistant_content,
                assistant_created_at=assistant_created_at,
                mode=mode,
                sources=sources,
                title=title,
            )
            if attachment_ids and attachment_store_ is not None:
                attachment_store_.link_attachments_in_connection(
                    connection,
                    attachment_ids,
                    conversation_id=conversation_id,
                    message_id=user_message_id,
                    user_id=attachment_user_id,
                    linked_at=attachment_linked_at,
                )

    def _save_turn_in_connection(
        self,
        connection: Connection,
        *,
        conversation_id: str,
        user_id: str | None,
        knowledge_base_id: str,
        user_message_id: str,
        user_content: str,
        user_created_at: datetime,
        assistant_message_id: str,
        assistant_content: str,
        assistant_created_at: datetime,
        mode: str,
        sources: list[SourceSnippet],
        title: str | None,
    ) -> None:
        """Persist one complete user/assistant turn using an existing transaction."""

        user_created_at_text = user_created_at.isoformat()
        assistant_created_at_text = assistant_created_at.isoformat()
        resolved_title = (
            truncate_text(title, limit=80)
            if title
            else truncate_text(
                user_content,
                limit=80,
            )
        )
        preview = truncate_text(assistant_content, limit=120)
        sources_json = json.dumps(
            [source.model_dump(mode="json") for source in sources],
            ensure_ascii=False,
        )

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
                resolved_title,
                user_created_at_text,
                assistant_created_at_text,
                assistant_created_at_text,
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
                user_created_at_text,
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
                assistant_created_at_text,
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
        message_count = int(row["message_count"])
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
                assistant_created_at_text,
                assistant_created_at_text,
                preview,
                conversation_id,
            ),
        )

    def list_conversations(
        self,
        *,
        user_id: str | None = None,
        limit: int = 20,
        query: str | None = None,
    ) -> ConversationListResponse:
        """Return persisted conversations ordered by latest activity."""

        self._ensure_schema()
        statement = """
            SELECT conversation_id, user_id, knowledge_base_id, title,
                   created_at, updated_at, last_message_at,
                   last_message_preview, message_count
            FROM conversations
            """
        normalized_query = self._normalize_search_query(query)
        where_clauses: list[str] = []
        parameters: list[object] = []
        if user_id:
            where_clauses.append("user_id = ?")
            parameters.append(user_id)
        if normalized_query:
            like_pattern = self._build_like_pattern(normalized_query)
            where_clauses.append(
                "(title LIKE ? ESCAPE '\\' OR last_message_preview LIKE ? ESCAPE '\\')"
            )
            parameters.extend([like_pattern, like_pattern])
        if where_clauses:
            statement += f" WHERE {' AND '.join(where_clauses)}"
        statement += " ORDER BY last_message_at DESC LIMIT ?"
        parameters.append(limit)

        with self._connect() as connection:
            rows = connection.execute(statement, tuple(parameters)).fetchall()

        return ConversationListResponse(
            items=[self._row_to_summary(row) for row in rows]
        )

    def get_conversation_messages(
        self,
        conversation_id: str,
        *,
        user_id: str | None = None,
    ) -> ConversationMessagesResponse | None:
        """Return one persisted conversation and its full message history."""

        self._ensure_schema()
        conversation_query = """
            SELECT conversation_id, user_id, knowledge_base_id, title,
                   created_at, updated_at
            FROM conversations
            WHERE conversation_id = ?
            """
        parameters: list[object] = [conversation_id]
        if user_id:
            conversation_query += " AND user_id = ?"
            parameters.append(user_id)

        with self._connect() as connection:
            conversation_row = connection.execute(
                conversation_query,
                tuple(parameters),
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

    def list_conversation_search_candidates(
        self,
        *,
        user_id: str | None = None,
        limit: int = 100,
    ) -> list[ConversationSearchCandidate]:
        """Return recent conversations together with their message contents."""

        self._ensure_schema()
        statement = """
            SELECT conversation_id, user_id, knowledge_base_id, title,
                   created_at, updated_at, last_message_at,
                   last_message_preview, message_count
            FROM conversations
            """
        parameters: list[object] = []
        if user_id:
            statement += " WHERE user_id = ?"
            parameters.append(user_id)
        statement += " ORDER BY last_message_at DESC LIMIT ?"
        parameters.append(limit)

        with self._connect() as connection:
            conversation_rows = connection.execute(
                statement,
                tuple(parameters),
            ).fetchall()
            if not conversation_rows:
                return []

            conversation_ids = [
                str(row["conversation_id"]) for row in conversation_rows
            ]
            placeholders = ", ".join("?" for _ in conversation_ids)
            message_rows = connection.execute(
                f"""
                SELECT conversation_id, content
                FROM messages
                WHERE conversation_id IN ({placeholders})
                ORDER BY created_at ASC, rowid ASC
                """,
                tuple(conversation_ids),
            ).fetchall()

        message_contents_by_conversation = {
            conversation_id: [] for conversation_id in conversation_ids
        }
        for row in message_rows:
            conversation_id = str(row["conversation_id"])
            message_contents_by_conversation[conversation_id].append(
                str(row["content"])
            )

        return [
            ConversationSearchCandidate(
                summary=self._row_to_summary(row),
                message_contents=tuple(
                    message_contents_by_conversation[
                        str(row["conversation_id"])
                        ]
                ),
            )
            for row in conversation_rows
        ]

    def delete_conversation(
        self,
        conversation_id: str,
        *,
        user_id: str | None = None,
    ) -> bool:
        """Delete one persisted conversation and its message history."""

        self._ensure_schema()
        statement = "DELETE FROM conversations WHERE conversation_id = ?"
        parameters: list[object] = [conversation_id]
        if user_id:
            statement += " AND user_id = ?"
            parameters.append(user_id)

        with self._connect() as connection:
            cursor = connection.execute(statement, tuple(parameters))
            return cursor.rowcount > 0

    def list_recent_user_messages(self, since: datetime) -> list[str]:
        """返回 ``created_at >= since`` 的所有用户提问内容，按时间升序。

        给排行榜服务用：把同学最近问的所有问题拉出来，交给上层做聚类
        并产出 top-N 榜单（见 :mod:`app.reco.leaderboard`）。
        """

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT content
                FROM messages
                WHERE role = 'user' AND created_at >= ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (since.isoformat(),),
            ).fetchall()
        return [str(row["content"]) for row in rows]

    def list_recent_user_messages_detailed(
        self, since: datetime
    ) -> list[RecentUserMessage]:
        """返回 ``created_at >= since`` 的用户提问及其 user_id / 时间戳。

        排行榜 Phase 2 需要：
        - ``user_id``：同人去重（一个人反复问同一问题只计一次）
        - ``created_at``：时间衰减（最近活跃的话题排名更高）

        ``user_id`` 取自所属会话的 ``conversations.user_id``。
        """

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT m.content AS content,
                       c.user_id AS user_id,
                       m.created_at AS created_at
                FROM messages AS m
                JOIN conversations AS c
                    ON m.conversation_id = c.conversation_id
                WHERE m.role = 'user' AND m.created_at >= ?
                ORDER BY m.created_at ASC, m.rowid ASC
                """,
                (since.isoformat(),),
            ).fetchall()
        return [
            RecentUserMessage(
                content=str(row["content"]),
                user_id=row["user_id"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def _ensure_schema(self) -> None:
        """Create the required SQLite schema once per process."""

        if self._schema_ready:
            return

        with self._connect() as connection:
            connection.executescript("""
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

                CREATE INDEX IF NOT EXISTS idx_conversations_user_last_message_at
                ON conversations(user_id, last_message_at DESC);
                """)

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

    def _normalize_search_query(self, query: str | None) -> str | None:
        """Normalize optional search text used by conversation list queries."""

        if query is None:
            return None
        stripped = query.strip()
        return stripped or None

    def _build_like_pattern(self, query: str) -> str:
        """Escape LIKE wildcards for substring search against SQLite."""

        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped}%"


conversation_store = ConversationStore()
