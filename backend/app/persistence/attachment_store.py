"""SQLite-backed persistence for uploaded chat attachments."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from sqlite3 import Connection, Row, connect

from app.config import Settings, settings
from app.models.schemas import ChatAttachment


@dataclass(frozen=True)
class AttachmentRecord:
    """Stored attachment metadata together with its local file path."""

    attachment: ChatAttachment
    user_id: str | None
    conversation_id: str | None
    message_id: str | None
    stored_path: Path


class AttachmentStore:
    """Persist uploaded chat attachments in the application SQLite database."""

    def __init__(self, config: Settings = settings) -> None:
        self._config = config
        self._schema_ready = False

    def save_attachment(
        self,
        *,
        attachment: ChatAttachment,
        stored_path: Path,
        user_id: str | None,
    ) -> ChatAttachment:
        """Insert one uploaded attachment before it is linked to a message."""

        self._ensure_schema()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_attachments (
                    attachment_id,
                    conversation_id,
                    message_id,
                    user_id,
                    kind,
                    mime_type,
                    file_name,
                    file_size,
                    summary,
                    extracted_text,
                    stored_path,
                    created_at,
                    linked_at
                ) VALUES (?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    attachment.attachment_id,
                    user_id,
                    attachment.kind,
                    attachment.mime_type,
                    attachment.file_name,
                    attachment.file_size,
                    attachment.summary,
                    attachment.extracted_text,
                    str(stored_path),
                    attachment.created_at.isoformat(),
                ),
            )
        return attachment

    def get_attachment_records(
        self,
        attachment_ids: list[str],
        *,
        user_id: str | None,
    ) -> list[AttachmentRecord]:
        """Load uploaded attachments in the same order as the given ids."""

        if not attachment_ids:
            return []

        self._ensure_schema()
        with self._connect() as connection:
            return self._get_attachment_records_in_connection(
                connection,
                attachment_ids,
                user_id=user_id,
            )

    def link_attachments(
        self,
        attachment_ids: list[str],
        *,
        conversation_id: str,
        message_id: str,
        user_id: str | None,
        linked_at: datetime,
    ) -> list[ChatAttachment]:
        """Associate uploaded attachments with one persisted user message."""

        self._ensure_schema()
        with self._connect() as connection:
            return self.link_attachments_in_connection(
                connection,
                attachment_ids,
                conversation_id=conversation_id,
                message_id=message_id,
                user_id=user_id,
                linked_at=linked_at,
            )

    def link_attachments_in_connection(
        self,
        connection: Connection,
        attachment_ids: list[str],
        *,
        conversation_id: str,
        message_id: str,
        user_id: str | None,
        linked_at: datetime,
    ) -> list[ChatAttachment]:
        """Associate uploaded attachments using one existing SQLite transaction."""

        if not attachment_ids:
            return []

        self._ensure_schema()
        records = self._get_attachment_records_in_connection(
            connection,
            attachment_ids,
            user_id=user_id,
        )
        if len(records) != len(attachment_ids):
            raise RuntimeError("存在无效或无权访问的附件引用。")

        for record in records:
            if record.message_id is not None and record.message_id != message_id:
                raise RuntimeError("附件已绑定到其他消息，不能重复发送。")
            connection.execute(
                """
                UPDATE chat_attachments
                SET conversation_id = ?,
                    message_id = ?,
                    linked_at = ?
                WHERE attachment_id = ?
                """,
                (
                    conversation_id,
                    message_id,
                    linked_at.isoformat(),
                    record.attachment.attachment_id,
                ),
            )

        return [record.attachment for record in records]

    def list_message_attachments(self, message_id: str) -> list[ChatAttachment]:
        """Return all attachments linked to one user message."""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT attachment_id, conversation_id, message_id, user_id,
                       kind, mime_type, file_name, file_size,
                       summary, extracted_text, stored_path, created_at
                FROM chat_attachments
                WHERE message_id = ?
                ORDER BY rowid ASC
                """,
                (message_id,),
            ).fetchall()
        return [self._row_to_record(row).attachment for row in rows]

    def list_conversation_attachment_records(
        self,
        conversation_id: str,
        *,
        user_id: str | None = None,
    ) -> list[AttachmentRecord]:
        """Return attachment records currently linked to one conversation."""

        self._ensure_schema()
        statement = """
            SELECT attachment_id, conversation_id, message_id, user_id,
                   kind, mime_type, file_name, file_size,
                   summary, extracted_text, stored_path, created_at
            FROM chat_attachments
            WHERE conversation_id = ?
        """
        parameters: list[object] = [conversation_id]
        if user_id is not None:
            statement += " AND user_id = ?"
            parameters.append(user_id)

        with self._connect() as connection:
            rows = connection.execute(statement, tuple(parameters)).fetchall()

        return [self._row_to_record(row) for row in rows]

    def delete_unlinked_attachments(
        self,
        attachment_ids: list[str],
        *,
        user_id: str | None,
    ) -> list[AttachmentRecord]:
        """Delete unlinked attachments owned by one user scope."""

        if not attachment_ids:
            return []

        records = self.get_attachment_records(attachment_ids, user_id=user_id)
        unlinked_records = [
            record
            for record in records
            if record.conversation_id is None and record.message_id is None
        ]
        if not unlinked_records:
            return []

        record_ids = [record.attachment.attachment_id for record in unlinked_records]
        placeholders = ", ".join("?" for _ in record_ids)
        statement = f"""
            DELETE FROM chat_attachments
            WHERE attachment_id IN ({placeholders})
              AND conversation_id IS NULL
              AND message_id IS NULL
        """
        parameters: list[object] = list(record_ids)
        if user_id is None:
            statement += " AND user_id IS NULL"
        else:
            statement += " AND user_id = ?"
            parameters.append(user_id)

        self._ensure_schema()
        with self._connect() as connection:
            connection.execute(statement, tuple(parameters))

        return unlinked_records

    def delete_stale_unlinked_attachments(
        self,
        *,
        created_before: datetime,
    ) -> list[AttachmentRecord]:
        """Delete all unlinked attachments older than the given timestamp."""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT attachment_id, conversation_id, message_id, user_id,
                       kind, mime_type, file_name, file_size,
                       summary, extracted_text, stored_path, created_at
                FROM chat_attachments
                WHERE conversation_id IS NULL
                  AND message_id IS NULL
                  AND created_at < ?
                """,
                (created_before.isoformat(),),
            ).fetchall()

            records = [self._row_to_record(row) for row in rows]
            if not records:
                return []

            attachment_ids = [record.attachment.attachment_id for record in records]
            placeholders = ", ".join("?" for _ in attachment_ids)
            connection.execute(
                f"""
                DELETE FROM chat_attachments
                WHERE attachment_id IN ({placeholders})
                  AND conversation_id IS NULL
                  AND message_id IS NULL
                """,
                tuple(attachment_ids),
            )

        return records

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return

        # chat_attachments has foreign keys to the conversation tables, so a
        # fresh SQLite database must create those parent tables first.
        from app.persistence.conversation_store import ConversationStore

        ConversationStore(self._config)._ensure_schema()

        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS chat_attachments (
                    attachment_id TEXT PRIMARY KEY,
                    conversation_id TEXT,
                    message_id TEXT,
                    user_id TEXT,
                    kind TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    extracted_text TEXT NOT NULL DEFAULT '',
                    stored_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    linked_at TEXT,
                    FOREIGN KEY(conversation_id)
                        REFERENCES conversations(conversation_id)
                        ON DELETE CASCADE,
                    FOREIGN KEY(message_id)
                        REFERENCES messages(message_id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chat_attachments_message_id
                ON chat_attachments(message_id);

                CREATE INDEX IF NOT EXISTS idx_chat_attachments_conversation_id
                ON chat_attachments(conversation_id);
                """)

        self._schema_ready = True

    def _get_attachment_records_in_connection(
        self,
        connection: Connection,
        attachment_ids: list[str],
        *,
        user_id: str | None,
    ) -> list[AttachmentRecord]:
        placeholders = ", ".join("?" for _ in attachment_ids)
        parameters: list[object] = list(attachment_ids)
        statement = f"""
            SELECT attachment_id, conversation_id, message_id, user_id,
                   kind, mime_type, file_name, file_size,
                   summary, extracted_text, stored_path, created_at
            FROM chat_attachments
            WHERE attachment_id IN ({placeholders})
        """
        if user_id is None:
            statement += " AND user_id IS NULL"
        else:
            statement += " AND user_id = ?"
            parameters.append(user_id)

        rows = connection.execute(statement, tuple(parameters)).fetchall()
        row_by_id = {
            str(row["attachment_id"]): self._row_to_record(row) for row in rows
        }
        return [
            row_by_id[attachment_id]
            for attachment_id in attachment_ids
            if attachment_id in row_by_id
        ]

    def _connect(self) -> Connection:
        database_path = self._config.app_sqlite_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect(database_path)
        connection.row_factory = Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _row_to_record(self, row: Row) -> AttachmentRecord:
        attachment = ChatAttachment(
            attachment_id=str(row["attachment_id"]),
            kind=str(row["kind"]),
            mime_type=str(row["mime_type"]),
            file_name=str(row["file_name"]),
            file_size=int(row["file_size"]),
            summary=str(row["summary"]),
            extracted_text=str(row["extracted_text"]),
            created_at=row["created_at"],
        )
        return AttachmentRecord(
            attachment=attachment,
            user_id=row["user_id"],
            conversation_id=row["conversation_id"],
            message_id=row["message_id"],
            stored_path=Path(str(row["stored_path"])),
        )


attachment_store = AttachmentStore()
