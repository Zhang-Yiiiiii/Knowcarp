"""SQLite-backed persistence for post collection (bookmark) records."""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, connect

from app.config import settings
from app.persistence.stats import incr_post_collect, decr_post_collect


@dataclass(frozen=True)
class CollectItem:
    post_id: int
    title: str
    board: str
    author_user_id: int
    collected_at: str


class CollectStore:
    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def collect(self, user_id: int, post_id: int) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO user_collect (user_id, post_id) VALUES (?, ?)",
                    (user_id, post_id),
                )
                incr_post_collect(conn, post_id)
                conn.commit()
            except Exception:
                pass  # already collected

    def uncollect(self, user_id: int, post_id: int) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM user_collect WHERE user_id = ? AND post_id = ?",
                (user_id, post_id),
            )
            if cur.rowcount > 0:
                decr_post_collect(conn, post_id)
                conn.commit()

    def is_collected(self, user_id: int, post_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM user_collect WHERE user_id = ? AND post_id = ?",
                (user_id, post_id),
            ).fetchone()
            return row is not None

    def get_collections(
        self, user_id: int, page: int = 1, page_size: int = 20
    ) -> list[CollectItem]:
        offset = (page - 1) * page_size
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT p.post_id, p.title, p.board, p.user_id, c.created_at
                   FROM user_collect c
                   JOIN post_v2 p ON p.post_id = c.post_id
                   WHERE c.user_id = ? AND p.status = 'published'
                   ORDER BY c.created_at DESC LIMIT ? OFFSET ?""",
                (user_id, page_size, offset),
            ).fetchall()
        return [
            CollectItem(r[0], r[1], r[2], r[3], r[4]) for r in rows
        ]

    def count_by_post(self, post_id: int) -> int:
        with self._connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM user_collect WHERE post_id = ?", (post_id,)
            ).fetchone()[0]
