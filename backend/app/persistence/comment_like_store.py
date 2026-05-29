"""SQLite-backed persistence for comment like records."""

from __future__ import annotations

from sqlite3 import Connection, connect

from app.config import settings
from app.persistence.stats import incr_comment_like, decr_comment_like


class CommentLikeStore:
    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def like(self, user_id: int, comment_id: int) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO comment_like (user_id, comment_id) VALUES (?, ?)",
                    (user_id, comment_id),
                )
                incr_comment_like(conn, comment_id)
                conn.commit()
            except Exception:
                pass  # already liked

    def unlike(self, user_id: int, comment_id: int) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM comment_like WHERE user_id = ? AND comment_id = ?",
                (user_id, comment_id),
            )
            if cur.rowcount > 0:
                decr_comment_like(conn, comment_id)
                conn.commit()

    def is_liked(self, user_id: int, comment_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM comment_like WHERE user_id = ? AND comment_id = ?",
                (user_id, comment_id),
            ).fetchone()
            return row is not None

    def count_by_comment(self, comment_id: int) -> int:
        with self._connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM comment_like WHERE comment_id = ?",
                (comment_id,),
            ).fetchone()[0]

    def get_liked_comment_ids(self, user_id: int, comment_ids: list[int]) -> set[int]:
        """Batch check: which comment_ids did this user like."""
        if not comment_ids:
            return set()
        placeholders = ",".join("?" * len(comment_ids))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT comment_id FROM comment_like WHERE user_id = ? AND comment_id IN ({placeholders})",
                [user_id] + comment_ids,
            ).fetchall()
        return {r[0] for r in rows}
