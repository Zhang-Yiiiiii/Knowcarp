"""SQLite-backed persistence for post share records."""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, connect

from app.config import settings
from app.persistence.stats import incr_post_share


@dataclass(frozen=True)
class ShareItem:
    post_id: int
    title: str
    board: str
    shared_at: str


class ShareStore:
    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def share(self, user_id: int, post_id: int) -> None:
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO user_share (user_id, post_id) VALUES (?, ?)",
                    (user_id, post_id),
                )
                incr_post_share(conn, post_id)
                conn.commit()
            except Exception:
                pass  # already shared

    def get_shares(
        self, user_id: int, page: int = 1, page_size: int = 20
    ) -> list[ShareItem]:
        offset = (page - 1) * page_size
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT p.post_id, p.title, p.board, s.created_at
                   FROM user_share s
                   JOIN post_v2 p ON p.post_id = s.post_id
                   WHERE s.user_id = ? AND p.status = 'published'
                   ORDER BY s.created_at DESC LIMIT ? OFFSET ?""",
                (user_id, page_size, offset),
            ).fetchall()
        return [ShareItem(r[0], r[1], r[2], r[3]) for r in rows]

    def count_by_post(self, post_id: int) -> int:
        with self._connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM user_share WHERE post_id = ?", (post_id,)
            ).fetchone()[0]
