"""Lightweight post v2 store — extends old post_store with v2 schema support.

Old post_store.py continues to work with its own tables (posts, post_comments, etc.).
This module provides read/write access to the v2 tables (post_v2, post_comment_v2, user_like_v2).
"""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, connect
from typing import Optional

from app.config import settings
from app.persistence.stats import (
    incr_post_view,
    incr_post_comment,
    decr_post_comment,
    incr_user_post_count,
)


@dataclass(frozen=True)
class PostV2Record:
    post_id: int
    user_id: int
    board: str
    title: str
    content: str
    view_count: int
    like_count: int
    collect_count: int
    share_count: int
    comment_count: int
    status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CommentV2Record:
    comment_id: int
    post_id: int
    user_id: int
    parent_comment_id: Optional[int]
    content: str
    like_count: int
    status: str
    created_at: str


class PostV2Store:
    """Minimal CRUD for post_v2 and post_comment_v2 tables."""

    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    # ---- post_v2 ----

    def create_post(self, user_id: int, board: str, title: str, content: str) -> PostV2Record:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO post_v2 (user_id, board, title, content)
                   VALUES (?, ?, ?, ?)""",
                (user_id, board, title, content),
            )
            post_id = cur.lastrowid
            incr_user_post_count(conn, user_id)
            conn.commit()
            return self.get_post(post_id)

    def get_post(self, post_id: int) -> PostV2Record | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT post_id, user_id, board, title, content, view_count, like_count, collect_count, share_count, comment_count, status, created_at, updated_at FROM post_v2 WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            return PostV2Record(*row) if row else None

    def increment_view(self, post_id: int) -> None:
        """Increment view_count directly (caller does debounce)."""
        with self._connect() as conn:
            incr_post_view(conn, post_id)
            conn.commit()

    def soft_delete_post(self, post_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE post_v2 SET status = 'deleted', updated_at = datetime('now','localtime') WHERE post_id = ? AND status = 'published'",
                (post_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    # ---- post_comment_v2 ----

    def create_comment(
        self, post_id: int, user_id: int, content: str, parent_comment_id: int | None = None
    ) -> CommentV2Record:
        with self._connect() as conn:
            if parent_comment_id is not None:
                parent = conn.execute(
                    "SELECT parent_comment_id FROM post_comment_v2 WHERE comment_id = ?",
                    (parent_comment_id,),
                ).fetchone()
                if parent and parent[0] is not None:
                    raise ValueError("Cannot reply to a reply (only one nesting level)")

            cur = conn.execute(
                """INSERT INTO post_comment_v2 (post_id, user_id, content, parent_comment_id)
                   VALUES (?, ?, ?, ?)""",
                (post_id, user_id, content, parent_comment_id),
            )
            comment_id = cur.lastrowid
            incr_post_comment(conn, post_id)
            conn.commit()
            return self.get_comment(comment_id)

    def get_comment(self, comment_id: int) -> CommentV2Record | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT comment_id, post_id, user_id, parent_comment_id, content, like_count, status, created_at FROM post_comment_v2 WHERE comment_id = ?",
                (comment_id,),
            ).fetchone()
            return CommentV2Record(*row) if row else None

    def get_comments(
        self, post_id: int, parent_comment_id: int | None = None
    ) -> list[CommentV2Record]:
        with self._connect() as conn:
            if parent_comment_id is None:
                rows = conn.execute(
                    """SELECT comment_id, post_id, user_id, parent_comment_id, content, like_count, status, created_at
                       FROM post_comment_v2
                       WHERE post_id = ? AND parent_comment_id IS NULL AND status = 'published'
                       ORDER BY created_at DESC""",
                    (post_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT comment_id, post_id, user_id, parent_comment_id, content, like_count, status, created_at
                       FROM post_comment_v2
                       WHERE parent_comment_id = ? AND status = 'published'
                       ORDER BY created_at ASC""",
                    (parent_comment_id,),
                ).fetchall()
            return [CommentV2Record(*r) for r in rows]

    def soft_delete_comment(self, comment_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT post_id, status FROM post_comment_v2 WHERE comment_id = ?",
                (comment_id,),
            ).fetchone()
            if not row or row[1] == "deleted":
                return False
            conn.execute(
                "UPDATE post_comment_v2 SET status = 'deleted' WHERE comment_id = ?",
                (comment_id,),
            )
            decr_post_comment(conn, row[0])
            conn.commit()
            return True
