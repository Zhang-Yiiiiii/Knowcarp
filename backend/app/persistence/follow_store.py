"""SQLite-backed persistence for user follow relationships."""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, IntegrityError, connect
from typing import Optional

from app.config import settings
from app.persistence.stats import incr_follow_counts, decr_follow_counts


@dataclass(frozen=True)
class FollowItem:
    user_id: int
    username: str
    nickname: str
    avatar: str
    created_at: str


class FollowStore:
    """Persist follow/fan relationships."""

    def __init__(self, conn: Connection | None = None) -> None:
        self._conn = conn
        self._db_path = str(settings.app_sqlite_path)

    def _connect(self) -> Connection:
        if self._conn is not None:
            return self._conn
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def follow(self, user_id: int, follow_user_id: int) -> None:
        if user_id == follow_user_id:
            raise ValueError("Cannot follow yourself")
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO user_follow (user_id, follow_user_id) VALUES (?, ?)",
                (user_id, follow_user_id),
            )
            incr_follow_counts(conn, user_id, follow_user_id)
            conn.commit()
        except IntegrityError:
            # already following — silently ignore
            if not self._conn:
                conn.close()
            return
        if not self._conn:
            conn.close()

    def unfollow(self, user_id: int, follow_user_id: int) -> None:
        conn = self._connect()
        cur = conn.execute(
            "DELETE FROM user_follow WHERE user_id = ? AND follow_user_id = ?",
            (user_id, follow_user_id),
        )
        if cur.rowcount > 0:
            decr_follow_counts(conn, user_id, follow_user_id)
            conn.commit()
        if not self._conn:
            conn.close()

    def is_following(self, user_id: int, follow_user_id: int) -> bool:
        conn = self._connect()
        row = conn.execute(
            "SELECT 1 FROM user_follow WHERE user_id = ? AND follow_user_id = ?",
            (user_id, follow_user_id),
        ).fetchone()
        if not self._conn:
            conn.close()
        return row is not None

    def get_following(self, user_id: int, page: int = 1, page_size: int = 20) -> list[FollowItem]:
        offset = (page - 1) * page_size
        conn = self._connect()
        rows = conn.execute(
            """SELECT u.user_id, u.username, p.nickname, p.avatar, f.created_at
               FROM user_follow f
               JOIN users u ON u.user_id = f.follow_user_id
               JOIN user_profile p ON p.user_id = f.follow_user_id
               WHERE f.user_id = ? AND u.status = 'active'
               ORDER BY f.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset),
        ).fetchall()
        if not self._conn:
            conn.close()
        return [FollowItem(r[0], r[1], r[2] or "", r[3] or "", r[4]) for r in rows]

    def get_followers(self, user_id: int, page: int = 1, page_size: int = 20) -> list[FollowItem]:
        offset = (page - 1) * page_size
        conn = self._connect()
        rows = conn.execute(
            """SELECT u.user_id, u.username, p.nickname, p.avatar, f.created_at
               FROM user_follow f
               JOIN users u ON u.user_id = f.user_id
               JOIN user_profile p ON p.user_id = f.user_id
               WHERE f.follow_user_id = ? AND u.status = 'active'
               ORDER BY f.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset),
        ).fetchall()
        if not self._conn:
            conn.close()
        return [FollowItem(r[0], r[1], r[2] or "", r[3] or "", r[4]) for r in rows]

    def following_count(self, user_id: int) -> int:
        conn = self._connect()
        count = conn.execute(
            "SELECT COUNT(*) FROM user_follow WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        if not self._conn:
            conn.close()
        return count

    def follower_count(self, user_id: int) -> int:
        conn = self._connect()
        count = conn.execute(
            "SELECT COUNT(*) FROM user_follow WHERE follow_user_id = ?", (user_id,)
        ).fetchone()[0]
        if not self._conn:
            conn.close()
        return count


# 模块级单例
follow_store = FollowStore()
