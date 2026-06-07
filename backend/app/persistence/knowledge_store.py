"""SQLite-backed persistence for knowledge entries and review queue."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from sqlite3 import Connection, Row, connect

from app.config import Settings, settings


@dataclass(frozen=True)
class KnowledgeEntry:
    """In-memory representation of one knowledge entry row."""

    id: str
    question: str
    answer: str
    keywords: list[str]
    source: str
    status: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    reject_reason: str | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class EntryListResult:
    """Result of a paginated entry query."""

    items: list[KnowledgeEntry]
    total: int


class KnowledgeEntryStore:
    """Persist knowledge entries in the application SQLite database."""

    def __init__(self, config: Settings = settings) -> None:
        self._config = config
        self._schema_ready = False

    # ---- CRUD ----

    def create(
        self,
        entry_id: str,
        question: str,
        answer: str,
        keywords: list[str],
        source: str,
        status: str = "approved",
        created_by: str | None = None,
    ) -> KnowledgeEntry:
        now = datetime.now(timezone.utc).isoformat()
        keywords_json = json.dumps(keywords, ensure_ascii=False)
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO knowledge_entries (
                    id, question, answer, keywords, source, status,
                    created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (entry_id, question, answer, keywords_json, source, status, created_by, now, now),
            )
        return self.get(entry_id)

    def get(self, entry_id: str) -> KnowledgeEntry | None:
        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_entries WHERE id = ?", (entry_id,)
            ).fetchone()
        return self._row_to_entry(row) if row else None

    def list(
        self,
        *,
        status: str | None = None,
        source: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> EntryListResult:
        self._ensure_schema()
        conditions: list[str] = []
        params: list[object] = []
        if status:
            conditions.append("status = ?")
            params.append(status)
        if source:
            conditions.append("source = ?")
            params.append(source)
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""

        with self._connect() as conn:
            total_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM knowledge_entries" + where, params
            ).fetchone()
            total = int(total_row["cnt"])
            offset = (page - 1) * page_size
            rows = conn.execute(
                "SELECT * FROM knowledge_entries"
                + where
                + " ORDER BY created_at DESC LIMIT ? OFFSET ?",
                tuple(params) + (page_size, offset),
            ).fetchall()
        return EntryListResult(
            items=[self._row_to_entry(row) for row in rows],
            total=total,
        )

    def update(self, entry_id: str, **fields: object) -> KnowledgeEntry | None:
        allowed = {"question", "answer", "keywords", "status", "reviewed_by", "reviewed_at", "reject_reason"}
        updates = {}
        for k, v in fields.items():
            if k in allowed and v is not None:
                updates[k] = v
        if not updates:
            return self.get(entry_id)
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        if "keywords" in updates and isinstance(updates["keywords"], list):
            updates["keywords"] = json.dumps(updates["keywords"], ensure_ascii=False)
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [entry_id]
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT 1 FROM knowledge_entries WHERE id = ?", (entry_id,)
            ).fetchone()
            if row is None:
                conn.rollback()
                return None
            conn.execute(
                f"UPDATE knowledge_entries SET {set_clause} WHERE id = ?", values
            )
            conn.commit()
        return self.get(entry_id)

    def delete(self, entry_id: str) -> bool:
        self._ensure_schema()
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM knowledge_entries WHERE id = ?", (entry_id,)
            )
        return cursor.rowcount > 0

    # ---- schema ----

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS knowledge_entries (
                    id              TEXT PRIMARY KEY,
                    question        TEXT NOT NULL,
                    answer          TEXT NOT NULL,
                    keywords        TEXT NOT NULL DEFAULT '[]',
                    source          TEXT NOT NULL DEFAULT 'admin',
                    status          TEXT NOT NULL DEFAULT 'pending',
                    reviewed_by     TEXT,
                    reviewed_at     TEXT,
                    reject_reason   TEXT,
                    created_by      TEXT,
                    created_at      TEXT NOT NULL,
                    updated_at      TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_entries_status
                    ON knowledge_entries(status);
                CREATE INDEX IF NOT EXISTS idx_entries_source
                    ON knowledge_entries(source);
                CREATE INDEX IF NOT EXISTS idx_entries_created_at
                    ON knowledge_entries(created_at DESC);
                """)
        self._schema_ready = True

    def _connect(self) -> Connection:
        db_path = self._config.app_sqlite_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect(db_path)
        connection.row_factory = Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _row_to_entry(row: Row) -> KnowledgeEntry:
        raw_keywords = row["keywords"] or "[]"
        try:
            keywords = json.loads(raw_keywords)
        except (json.JSONDecodeError, TypeError):
            keywords = []
        return KnowledgeEntry(
            id=str(row["id"]),
            question=str(row["question"]),
            answer=str(row["answer"]),
            keywords=keywords,
            source=str(row["source"]),
            status=str(row["status"]),
            reviewed_by=row["reviewed_by"],
            reviewed_at=datetime.fromisoformat(row["reviewed_at"]) if row["reviewed_at"] else None,
            reject_reason=row["reject_reason"],
            created_by=row["created_by"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )


knowledge_entry_store = KnowledgeEntryStore()
