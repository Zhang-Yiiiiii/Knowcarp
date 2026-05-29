"""SQLite-backed persistence for post view history.

Keeps at most 100 records per user. View history is independent of post.view_count.
"""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, connect

from app.config import settings

MAX_VIEWS_PER_USER = 100


@dataclass(frozen=True)
class ViewItem:
    post_id: int
    title: str
    board: str
    viewed_at: str


class ViewStore:
    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def record(self, user_id: int, post_id: int) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE user_view SET viewed_at = datetime('now','localtime') WHERE user_id = ? AND post_id = ?",
                (user_id, post_id),
            )
            if cur.rowcount == 0:
                conn.execute(
                    "INSERT INTO user_view (user_id, post_id) VALUES (?, ?)",
                    (user_id, post_id),
                )
            # crop to MAX_VIEWS_PER_USER
            count = conn.execute(
                "SELECT COUNT(*) FROM user_view WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            if count > MAX_VIEWS_PER_USER:
                conn.execute(
                    """DELETE FROM user_view WHERE id IN (
                       SELECT id FROM user_view WHERE user_id = ?
                       ORDER BY viewed_at ASC LIMIT ?
                    )""",
                    (user_id, count - MAX_VIEWS_PER_USER),
                )
            conn.commit()

    def get_history(self, user_id: int, limit: int = 20) -> list[ViewItem]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT p.post_id, p.title, p.board, v.viewed_at
                   FROM user_view v
                   JOIN post_v2 p ON p.post_id = v.post_id
                   WHERE v.user_id = ? AND p.status = 'published'
                   ORDER BY v.viewed_at DESC LIMIT ?""",
                (user_id, limit),
            ).fetchall()
        return [ViewItem(r[0], r[1], r[2], r[3]) for r in rows]

    def count_by_post(self, post_id: int) -> int:
        with self._connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM user_view WHERE post_id = ?", (post_id,)
            ).fetchone()[0]
