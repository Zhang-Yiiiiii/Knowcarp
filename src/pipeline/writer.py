"""Writer — persist validated & cleaned articles to SQLite with Chinese FTS."""

from __future__ import annotations

import json
import sqlite3
import logging
from pathlib import Path
from datetime import datetime, timezone

import jieba

from src.pipeline.validator import ValidatedItem

logger = logging.getLogger(__name__)

# No FTS5 — Chinese not supported in default build.
# Instead, store jieba tokens in documents.tokens column.
# Search is done Python-side via query.py.
SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL,
    base_url    TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS documents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id       INTEGER REFERENCES sources(id),
    title           TEXT NOT NULL,
    url             TEXT,
    content         TEXT NOT NULL,
    content_length  INTEGER,
    tokens          TEXT,
    category        TEXT,
    keywords        TEXT,
    publish_date    TEXT,
    collected_at    TEXT,
    warnings        TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_documents_source_id ON documents(source_id);
CREATE INDEX IF NOT EXISTS idx_documents_category ON documents(category);
CREATE INDEX IF NOT EXISTS idx_documents_publish_date ON documents(publish_date);
CREATE INDEX IF NOT EXISTS idx_sources_type ON sources(source_type);
"""


def tokenize(text: str) -> str:
    """Cut text with jieba, return space-joined tokens for FTS5 simple tokenizer."""
    return " ".join(jieba.cut(text))


class Writer:
    """Write validated articles into SQLite with Chinese full-text search."""

    def __init__(self, db_path: str = "data/KnowCarp.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def write(self, items: list[ValidatedItem]) -> int:
        """Insert all items. Returns number of documents written."""
        source_cache = self._load_sources()
        count = 0

        for item in items:
            source_id = source_cache.get(item.source)
            if source_id is None:
                source_id = self._insert_source(item.source, item.source_type, "")
                source_cache[item.source] = source_id

            tokens = tokenize(item.title + " " + item.content)

            self.conn.execute(
                """INSERT OR IGNORE INTO documents
                   (source_id, title, url, content, content_length, tokens,
                    category, keywords, publish_date, collected_at, warnings)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    source_id, item.title, item.url, item.content,
                    item.content_length, tokens, item.source,
                    json.dumps(item.keywords, ensure_ascii=False) if item.keywords else "",
                    item.publish_date,
                    datetime.now(timezone.utc).isoformat(),
                    json.dumps(item.warnings) if item.warnings else "",
                ),
            )
            if self.conn.execute("SELECT changes()").fetchone()[0] > 0:
                count += 1

        self.conn.commit()
        logger.info("Writer: %d new documents → %s", count, self.db_path)

        doc_cnt = self.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        src_cnt = self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        logger.info("  Database: %d documents, %d sources", doc_cnt, src_cnt)
        return count

    def _load_sources(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT id, name FROM sources").fetchall()
        return {name: rid for rid, name in rows}

    def _insert_source(self, name: str, stype: str, base_url: str) -> int:
        self.conn.execute(
            "INSERT OR IGNORE INTO sources (name, source_type, base_url) VALUES (?, ?, ?)",
            (name, stype, base_url),
        )
        row = self.conn.execute(
            "SELECT id FROM sources WHERE name = ?", (name,)
        ).fetchone()
        return row[0] if row else 0

    def close(self):
        self.conn.close()
