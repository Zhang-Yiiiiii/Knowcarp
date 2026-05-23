"""Query helpers — Python-side search with jieba tokenization."""

from __future__ import annotations

import sqlite3
import jieba


class KBQuery:
    """Search and query the KnowCarp knowledge base."""

    def __init__(self, db_path: str = "data/KnowCarp.db"):
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row

    # ── Full-text search (jieba + LIKE) ─────────────────────────

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Chinese full-text search using jieba tokenization.

        Strategy: jieba-cut the query → each token searched via LIKE.
        Results ranked by number of matching tokens.
        """
        tokens = list(jieba.cut(query))
        if not tokens:
            return []

        # Filter：每个 token 至少要匹配一个
        clauses = []
        params = []
        for t in tokens:
            clauses.append("d.content LIKE ?")
            params.append(f"%{t}%")

        where = " OR ".join(clauses)
        # Also search tokens column for speed
        sql = f"""
            SELECT d.id, d.title, d.url, d.content, d.tokens, d.publish_date,
                   s.name AS source, s.source_type
            FROM documents d JOIN sources s ON d.source_id = s.id
            WHERE {where}
            ORDER BY d.content_length ASC
            LIMIT ?
        """
        params.append(limit * 3)  # Over-fetch for ranking
        rows = self.conn.execute(sql, params).fetchall()

        # Rank: count matching tokens
        scored = []
        for r in rows:
            d = dict(r)
            score = sum(1 for t in tokens if t in (d.get("tokens") or ""))
            if score > 0:
                scored.append((score, d))

        scored.sort(key=lambda x: -x[0])
        return [s[1] for s in scored[:limit]]

    # ── Simple queries ──────────────────────────────────────────

    def by_source(self, source_name: str, limit: int = 20) -> list[dict]:
        sql = """
            SELECT d.title, d.url, d.content, d.publish_date
            FROM documents d JOIN sources s ON d.source_id = s.id
            WHERE s.name = ? ORDER BY d.publish_date DESC LIMIT ?
        """
        return [dict(r) for r in self.conn.execute(sql, (source_name, limit)).fetchall()]

    def by_date_range(self, start: str, end: str, limit: int = 50) -> list[dict]:
        sql = """
            SELECT title, url, publish_date, s.name AS source
            FROM documents d JOIN sources s ON d.source_id = s.id
            WHERE publish_date >= ? AND publish_date <= ?
            ORDER BY publish_date DESC LIMIT ?
        """
        return [dict(r) for r in self.conn.execute(sql, (start, end, limit)).fetchall()]

    def stats(self) -> dict:
        return {
            "documents": self.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
            "sources": self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
        }

    def close(self):
        self.conn.close()
