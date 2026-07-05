"""SQLite persistence for minimal post feed and post interactions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
from sqlite3 import Connection, Row, connect
from uuid import uuid4

from app.config import Settings, settings
from app.persistence.stats import incr_post_like, decr_post_like


@dataclass(frozen=True)
class PostRecord:
    """A post row with user-specific interaction state."""

    post_id: str
    board: str
    title: str
    content: str
    author_name: str
    author_user_id: str | None
    created_at: str
    like_count: int
    comment_count: int
    collect_count: int
    liked_by_me: bool
    collected_by_me: bool


@dataclass(frozen=True)
class PostInteractionState:
    """Latest counters after a post interaction."""

    post_id: str
    like_count: int
    comment_count: int
    collect_count: int
    liked_by_me: bool
    collected_by_me: bool
    is_new_like: bool = False  # 是否首次点赞（true=新插入，false=已存在/重复）


@dataclass(frozen=True)
class PostCommentRecord:
    """A post comment row with user-specific liked state and replies.

    `featured` 标记 admin approve 关联知识条目时勾选「这条评论是关键信息」的评论；
    前端展示时给徽章 + 置顶到评论列表顶部。
    """

    comment_id: str
    post_id: str
    parent_comment_id: str | None
    author_name: str
    content: str
    created_at: str
    like_count: int
    liked_by_me: bool
    reply_count: int
    replies: list["PostCommentRecord"]
    post_comment_count: int | None = None
    featured: bool = False
    author_user_id: int | None = None  # 评论作者用户 ID（回复通知用）


@dataclass(frozen=True)
class PostCommentInteractionState:
    """Latest counters after a comment interaction."""

    comment_id: str
    post_id: str
    like_count: int
    liked_by_me: bool


@dataclass(frozen=True)
class PostEventRecord:
    """A tracked post behavior event used by online recommendation."""

    post_id: str
    user_id: str
    event_type: str
    scene: str
    dwell_ms: int | None
    created_at: str


@dataclass(frozen=True)
class SeedData:
    """Post and comment seed rows loaded from the configured JSON file."""

    posts: list[tuple[str, str, str, str, str, str, int, int, int | None]]
    comments: list[tuple[str, str, str | None, str, str, str, int]]


class PostStore:
    """Persist the MVP post list, detail records, and likes in SQLite."""

    def __init__(self, config: Settings = settings) -> None:
        """Store runtime configuration for database connections."""

        self._config = config
        self._schema_ready = False

    def list_posts(self, *, user_id: str | None = None, limit: int = 10) -> list[PostRecord]:
        """Return posts ordered for the feed with per-user liked state."""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.author_user_id,
                       posts.created_at, posts.like_count, posts.collect_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN ? IS NOT NULL AND likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me,
                       CASE
                           WHEN ? IS NOT NULL AND collects.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS collected_by_me
                FROM posts
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                LEFT JOIN user_collect AS collects
                    ON collects.post_id = posts.post_id
                   AND collects.user_id = ?
                ORDER BY posts.created_at DESC, posts.like_count DESC, posts.post_id ASC
                LIMIT ?
                """,
                (user_id, user_id, user_id, user_id, max(1, int(limit))),
            ).fetchall()
        return [self._row_to_post(row) for row in rows]

    def list_hot_posts(
        self, *, user_id: str | None = None, limit: int = 10
    ) -> list[tuple[PostRecord, int]]:
        """按点赞、阅读全文和评论的加权热度返回帖子。"""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.author_user_id,
                       posts.created_at, posts.like_count, posts.collect_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN ? IS NOT NULL AND likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me,
                       CASE
                           WHEN ? IS NOT NULL AND collects.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS collected_by_me,
                       (
                           posts.like_count * 3
                           + (
                               SELECT COUNT(*)
                               FROM post_events AS events
                               WHERE events.post_id = posts.post_id
                                 AND events.event_type = 'read'
                           ) * 2
                           + (
                               SELECT COUNT(*)
                               FROM post_comments AS comments
                               WHERE comments.post_id = posts.post_id
                           ) * 4
                           + posts.collect_count * 5
                       ) AS hot_score
                FROM posts
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                LEFT JOIN user_collect AS collects
                    ON collects.post_id = posts.post_id
                   AND collects.user_id = ?
                ORDER BY hot_score DESC, posts.like_count DESC,
                         comment_count DESC, posts.created_at DESC,
                         posts.post_id ASC
                LIMIT ?
                """,
                (user_id, user_id, user_id, user_id, max(1, int(limit))),
            ).fetchall()
        return [(self._row_to_post(row), int(row["hot_score"])) for row in rows]

    def list_user_posts(
        self, *, user_id: int, limit: int = 20, offset: int = 0
    ) -> list[PostRecord]:
        """返回当前用户自己发布的帖子（按创建时间倒序，仅已发布状态）。"""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.author_user_id,
                       posts.created_at, posts.like_count, posts.collect_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me,
                       CASE
                           WHEN collects.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS collected_by_me
                FROM posts
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                LEFT JOIN user_collect AS collects
                    ON collects.post_id = posts.post_id
                   AND collects.user_id = ?
                WHERE posts.user_id = ? AND posts.status = 'published'
                ORDER BY posts.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, user_id, user_id, limit, offset),
            ).fetchall()
        return [self._row_to_post(row) for row in rows]

    def list_liked_posts(
        self, *, user_id: int, limit: int = 20, offset: int = 0
    ) -> list[PostRecord]:
        """返回当前用户点赞过的帖子（按点赞时间倒序）。"""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.author_user_id,
                       posts.created_at, posts.like_count, posts.collect_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       1 AS liked_by_me,
                       CASE
                           WHEN collects.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS collected_by_me
                FROM posts
                JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                LEFT JOIN user_collect AS collects
                    ON collects.post_id = posts.post_id
                   AND collects.user_id = ?
                WHERE posts.status = 'published'
                ORDER BY likes.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, user_id, limit, offset),
            ).fetchall()
        return [self._row_to_post(row) for row in rows]

    def list_collected_posts(
        self, *, user_id: int, limit: int = 20, offset: int = 0
    ) -> list[PostRecord]:
        """返回当前用户收藏过的帖子（按收藏时间倒序）。"""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.author_user_id,
                       posts.created_at, posts.like_count, posts.collect_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me,
                       1 AS collected_by_me
                FROM posts
                JOIN user_collect AS collects
                    ON collects.post_id = posts.post_id
                   AND collects.user_id = ?
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                WHERE posts.status = 'published'
                ORDER BY collects.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, user_id, limit, offset),
            ).fetchall()
        return [self._row_to_post(row) for row in rows]

    def get_post(self, post_id: str, *, user_id: str | None = None) -> PostRecord | None:
        """Return one post with per-user liked state, or None when missing."""

        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.author_user_id,
                       posts.created_at, posts.like_count, posts.collect_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN ? IS NOT NULL AND likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me,
                       CASE
                           WHEN ? IS NOT NULL AND collects.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS collected_by_me
                FROM posts
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                LEFT JOIN user_collect AS collects
                    ON collects.post_id = posts.post_id
                   AND collects.user_id = ?
                WHERE posts.post_id = ?
                """,
                (user_id, user_id, user_id, user_id, post_id),
            ).fetchone()
        return self._row_to_post(row) if row is not None else None

    def create_post(
        self,
        *,
        user_id: int,
        board: str,
        title: str,
        content: str,
    ) -> PostRecord:
        """创建用户发布的帖子，并返回可直接给接口层使用的记录。"""

        self._ensure_schema()
        post_id = f"post-{uuid4().hex[:16]}"
        now = datetime.now(UTC).isoformat()
        author_name = self._author_name_for_user(str(user_id))
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO posts (
                    post_id, user_id, board, title, content, author_name,
                    author_user_id, created_at, like_count, comment_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0)
                """,
                (
                    post_id,
                    user_id,
                    board.strip(),
                    title.strip(),
                    content.strip(),
                    author_name,
                    str(user_id),
                    now,
                ),
            )

        post = self.get_post(post_id, user_id=str(user_id))
        if post is None:
            raise RuntimeError("Created post could not be loaded.")
        return post

    def delete_post(self, post_id: str, *, user_id: int, allow_any: bool = False) -> str:
        """允许作者删除自己的帖子；allow_any=True 时允许管理员删除任意帖子。"""

        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT author_user_id FROM posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            if row is None:
                return "missing"
            author_user_id = row["author_user_id"]
            # author_user_id 存的是 TEXT，解析为 int 后比较
            try:
                author_uid = int(author_user_id) if author_user_id is not None else None
            except (ValueError, TypeError):
                author_uid = None
            if not allow_any and (author_uid is None or author_uid != user_id):
                return "forbidden"
            if self._is_configured_seed_post(post_id):
                connection.execute(
                    """
                    INSERT INTO post_seed_deletions (post_id, deleted_by)
                    VALUES (?, ?)
                    ON CONFLICT(post_id) DO UPDATE SET
                        deleted_by = excluded.deleted_by,
                        deleted_at = datetime('now','localtime')
                    """,
                    (post_id, user_id),
                )
            connection.execute("DELETE FROM posts WHERE post_id = ?", (post_id,))
        return "deleted"

    def get_post_author_user_id(self, post_id: str) -> int | None:
        """查询帖子作者的用户 ID（端点层调用，用于通知）。"""
        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT user_id FROM posts WHERE post_id = ?", (post_id,)
            ).fetchone()
        if row is None:
            return None
        return int(row["user_id"]) if row["user_id"] is not None else None

    def get_comment_author_user_id(self, comment_id: str) -> int | None:
        """查询评论作者的用户 ID（端点层调用，用于回复通知）。"""
        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT user_id FROM post_comments WHERE comment_id = ?", (comment_id,)
            ).fetchone()
        if row is None:
            return None
        return int(row["user_id"]) if row["user_id"] is not None else None

    def like_post(self, post_id: str, *, user_id: int) -> PostInteractionState | None:
        """Like one post for a user and return the latest counters.

        is_new_like 标记本次是否为首次点赞（INSERT OR IGNORE 的 rowcount > 0），
        供端点层决定是否创建通知。
        """

        self._ensure_schema()
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            if not self._post_exists(connection, post_id):
                return None
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO post_likes (post_id, user_id, created_at)
                VALUES (?, ?, ?)
                """,
                (post_id, user_id, now),
            )
            is_new = cursor.rowcount > 0
            if is_new:
                incr_post_like(connection, post_id)
            return self._interaction_state(connection, post_id, user_id, is_new_like=is_new)

    def unlike_post(self, post_id: str, *, user_id: int) -> PostInteractionState | None:
        """Remove one user's like and return the latest counters."""

        self._ensure_schema()
        with self._connect() as connection:
            if not self._post_exists(connection, post_id):
                return None
            cursor = connection.execute(
                """
                DELETE FROM post_likes
                WHERE post_id = ? AND user_id = ?
                """,
                (post_id, user_id),
            )
            if cursor.rowcount:
                decr_post_like(connection, post_id)
            return self._interaction_state(connection, post_id, user_id)

    def list_comments(
        self,
        post_id: str,
        *,
        user_id: str | None = None,
        sort: str = "default",
    ) -> list[PostCommentRecord] | None:
        """Return top-level comments with one-level replies for a post."""

        self._ensure_schema()
        with self._connect() as connection:
            if not self._post_exists(connection, post_id):
                return None
            top_rows = connection.execute(
                self._comment_select_sql(where="comments.post_id = ? AND comments.parent_comment_id IS NULL")
                + self._comment_order_sql(sort),
                (user_id, user_id, post_id),
            ).fetchall()
            comments: list[PostCommentRecord] = []
            for row in top_rows:
                replies = connection.execute(
                    self._comment_select_sql(where="comments.parent_comment_id = ?")
                    + self._comment_order_sql(sort),
                    (user_id, user_id, str(row["comment_id"])),
                ).fetchall()
                comments.append(
                    self._row_to_comment(
                        row,
                        replies=[self._row_to_comment(reply, replies=[]) for reply in replies],
                    )
                )
        return comments

    def create_comment(
        self,
        post_id: str,
        *,
        user_id: int,
        content: str,
        parent_comment_id: str | None = None,
    ) -> PostCommentRecord | None:
        """Create a top-level comment or one-level reply."""

        self._ensure_schema()
        now = datetime.now(UTC).isoformat()
        safe_content = content.strip()
        comment_id = f"comment-{uuid4().hex[:16]}"
        with self._connect() as connection:
            if not self._post_exists(connection, post_id):
                return None
            if parent_comment_id is not None:
                parent = self._comment_row(connection, parent_comment_id)
                if parent is None or str(parent["post_id"]) != post_id:
                    return None
                if parent["parent_comment_id"] is not None:
                    raise ValueError("回复只能挂在主评论下。")
            connection.execute(
                """
                INSERT INTO post_comments (
                    comment_id, post_id, user_id, parent_comment_id, author_name,
                    content, created_at, like_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    comment_id,
                    post_id,
                    user_id,
                    parent_comment_id,
                    self._author_name_for_user(str(user_id)),
                    safe_content,
                    now,
                ),
            )
            connection.execute(
                """
                UPDATE posts
                SET comment_count = comment_count + 1
                WHERE post_id = ?
                """,
                (post_id,),
            )
            row = self._comment_row(connection, comment_id, user_id=user_id)
            return self._row_to_comment(
                row,
                replies=[],
                post_comment_count=self._actual_comment_count(connection, post_id),
            )

    def like_comment(
        self, post_id: str, comment_id: str, *, user_id: int
    ) -> PostCommentInteractionState | None:
        """Like one comment for a user and return latest counters."""

        self._ensure_schema()
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            if self._comment_row(connection, comment_id, post_id=post_id) is None:
                return None
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO comment_likes (comment_id, user_id, created_at)
                VALUES (?, ?, ?)
                """,
                (comment_id, user_id, now),
            )
            if cursor.rowcount:
                connection.execute(
                    """
                    UPDATE post_comments
                    SET like_count = like_count + 1
                    WHERE comment_id = ?
                    """,
                    (comment_id,),
                )
            return self._comment_interaction_state(connection, comment_id, user_id)

    def unlike_comment(
        self, post_id: str, comment_id: str, *, user_id: int
    ) -> PostCommentInteractionState | None:
        """Remove one user's comment like and return latest counters."""

        self._ensure_schema()
        with self._connect() as connection:
            if self._comment_row(connection, comment_id, post_id=post_id) is None:
                return None
            cursor = connection.execute(
                """
                DELETE FROM comment_likes
                WHERE comment_id = ? AND user_id = ?
                """,
                (comment_id, user_id),
            )
            if cursor.rowcount:
                connection.execute(
                    """
                    UPDATE post_comments
                    SET like_count = MAX(0, like_count - 1)
                    WHERE comment_id = ?
                    """,
                    (comment_id,),
                )
            return self._comment_interaction_state(connection, comment_id, user_id)

    def record_post_events(self, user_id: str, events: list[dict]) -> int | None:
        """Persist frontend post behavior events for a stable user.

        返回 None 表示至少一个帖子不存在；调用方可转为 404，避免推荐数据里
        出现孤立行为记录。
        """

        self._ensure_schema()
        safe_user_id = user_id.strip()
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            for event in events:
                if not self._post_exists(connection, str(event["post_id"])):
                    return None
            for event in events:
                connection.execute(
                    """
                    INSERT INTO post_events (
                        event_id, post_id, user_id, event_type, scene,
                        dwell_ms, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"post-event-{uuid4().hex[:16]}",
                        str(event["post_id"]),
                        safe_user_id,
                        str(event["event_type"]),
                        str(event.get("scene") or "feed"),
                        event.get("dwell_ms"),
                        now,
                    ),
                )
        return len(events)

    def consumed_post_ids(self, user_id: str) -> set[str]:
        """Return posts consumed enough to filter from recommendations."""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT post_id
                FROM post_events
                WHERE user_id = ?
                  AND event_type IN ('read', 'comment_open', 'like')
                """,
                (user_id,),
            ).fetchall()
        return {str(row["post_id"]) for row in rows}

    def behavior_events(self, user_id: str) -> list[PostEventRecord]:
        """Return tracked behavior events for one user in write order."""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT post_id, user_id, event_type, scene, dwell_ms, created_at
                FROM post_events
                WHERE user_id = ?
                ORDER BY created_at ASC, event_id ASC
                """,
                (user_id,),
            ).fetchall()
        return [
            PostEventRecord(
                post_id=str(row["post_id"]),
                user_id=str(row["user_id"]),
                event_type=str(row["event_type"]),
                scene=str(row["scene"]),
                dwell_ms=row["dwell_ms"],
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    def event_user_ids(self) -> set[str]:
        """Return users that have tracked post behavior events."""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT DISTINCT user_id FROM post_events"
            ).fetchall()
        return {str(row["user_id"]) for row in rows}

    def _ensure_schema(self) -> None:
        """Create post tables and seed demo campus posts once per process."""

        if self._schema_ready:
            return

        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS posts (
                    post_id TEXT PRIMARY KEY,
                    user_id INTEGER REFERENCES users(user_id),
                    board TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    author_name TEXT NOT NULL,
                    author_user_id TEXT,
                    view_count INTEGER NOT NULL DEFAULT 0,
                    like_count INTEGER NOT NULL DEFAULT 0,
                    collect_count INTEGER NOT NULL DEFAULT 0,
                    share_count INTEGER NOT NULL DEFAULT 0,
                    comment_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'published',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS post_likes (
                    post_id TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (post_id, user_id),
                    FOREIGN KEY(post_id)
                        REFERENCES posts(post_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS post_comments (
                    comment_id TEXT PRIMARY KEY,
                    post_id TEXT NOT NULL,
                    user_id INTEGER REFERENCES users(user_id),
                    parent_comment_id TEXT,
                    author_name TEXT NOT NULL,
                    content TEXT NOT NULL,
                    like_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'published',
                    featured INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(post_id)
                        REFERENCES posts(post_id)
                        ON DELETE CASCADE,
                    FOREIGN KEY(parent_comment_id)
                        REFERENCES post_comments(comment_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS comment_likes (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id    INTEGER NOT NULL,
                    comment_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(comment_id)
                        REFERENCES post_comments(comment_id)
                        ON DELETE CASCADE
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid
                    ON comment_likes(user_id, comment_id);

                CREATE TABLE IF NOT EXISTS post_events (
                    event_id TEXT PRIMARY KEY,
                    post_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    scene TEXT NOT NULL,
                    dwell_ms INTEGER,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(post_id)
                        REFERENCES posts(post_id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_posts_feed_order
                ON posts(created_at DESC, like_count DESC);

                CREATE INDEX IF NOT EXISTS idx_post_comments_post_parent
                ON post_comments(post_id, parent_comment_id, like_count DESC, created_at DESC);

                CREATE INDEX IF NOT EXISTS idx_post_events_user_type_post
                ON post_events(user_id, event_type, post_id);

                CREATE INDEX IF NOT EXISTS idx_post_events_type_post
                ON post_events(event_type, post_id);

                CREATE TABLE IF NOT EXISTS post_seed_deletions (
                    post_id TEXT PRIMARY KEY,
                    deleted_by INTEGER,
                    deleted_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
                );
                """
            )
            self._ensure_post_author_user_id_column(connection)
            self._ensure_post_comment_featured_column(connection)
            self._ensure_new_schema_columns(connection)
            self._migrate_likes_user_id_to_integer(connection)
            seed_data = self._load_seed_data()
            inserted_post_ids = self._seed_posts(connection, seed_data.posts)
            self._seed_comments_for_posts(connection, inserted_post_ids, seed_data.comments)

        self._schema_ready = True

    def _seed_posts(
        self,
        connection: Connection,
        seed_rows: list[tuple[str, str, str, str, str, str, int, int, int | None]],
    ) -> dict[str, str]:
        """按 post_id 写入新种子帖，并刷新字段已变化的旧种子帖。"""

        inserted_post_ids: dict[str, str] = {}
        for row in seed_rows:
            post_id, board, title, content, author_name, created_at, like_count, comment_count, user_id = row
            if self._seed_post_was_deleted(connection, post_id):
                continue
            existing = self._post_seed_row(connection, post_id)
            if existing is not None:
                if self._seed_post_changed(existing, row):
                    connection.execute(
                        """
                        UPDATE posts
                        SET board = ?,
                            title = ?,
                            content = ?,
                            author_name = ?,
                            author_user_id = ?,
                            user_id = ?,
                            created_at = ?,
                            like_count = ?,
                            comment_count = ?
                        WHERE post_id = ?
                        """,
                        (
                            board,
                            title,
                            content,
                            author_name,
                            str(user_id) if user_id is not None else None,
                            user_id,
                            created_at,
                            like_count,
                            comment_count,
                            post_id,
                        ),
                    )
                continue
            connection.execute(
                """
                INSERT INTO posts (
                    post_id, user_id, board, title, content, author_name,
                    author_user_id, created_at, like_count, comment_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    post_id,
                    user_id,
                    board,
                    title,
                    content,
                    author_name,
                    str(user_id) if user_id is not None else None,
                    created_at,
                    like_count,
                    comment_count,
                ),
            )
            inserted_post_ids[post_id] = post_id
        return inserted_post_ids

    def _seed_comments_for_posts(
        self,
        connection: Connection,
        inserted_post_ids: dict[str, str],
        seed_rows: list[tuple[str, str, str | None, str, str, str, int]],
    ) -> None:
        """Insert demo comments only for posts inserted during this schema pass."""

        if not inserted_post_ids:
            return

        comment_id_map: dict[str, str] = {}
        for row in seed_rows:
            comment_id, post_id, parent_comment_id, author_name, content, created_at, like_count = row
            actual_post_id = inserted_post_ids.get(post_id)
            if actual_post_id is None:
                continue
            actual_comment_id = self._available_seed_id(
                connection,
                comment_id,
                table="post_comments",
                column="comment_id",
            )
            comment_id_map[comment_id] = actual_comment_id
            connection.execute(
                """
                INSERT INTO post_comments (
                    comment_id, post_id, parent_comment_id, author_name,
                    content, created_at, like_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    actual_comment_id,
                    actual_post_id,
                    comment_id_map.get(parent_comment_id) if parent_comment_id is not None else None,
                    author_name,
                    content,
                    created_at,
                    like_count,
                ),
            )

    def _post_seed_row(self, connection: Connection, post_id: str) -> Row | None:
        """读取已有帖子行，用于和种子文件里的字段逐项比较。"""

        return connection.execute(
            """
            SELECT post_id, board, title, content, author_name,
                   author_user_id, user_id, created_at, like_count, comment_count
            FROM posts
            WHERE post_id = ?
            """,
            (post_id,),
        ).fetchone()

    def _ensure_post_author_user_id_column(self, connection: Connection) -> None:
        """为旧 SQLite 库补齐帖子作者用户 ID 列。"""

        columns = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(posts)").fetchall()
        }
        if "author_user_id" not in columns:
            connection.execute("ALTER TABLE posts ADD COLUMN author_user_id TEXT")

    def _ensure_new_schema_columns(self, connection: Connection) -> None:
        """为旧库的 posts 和 post_comments 表补齐 v2 新增列（幂等）。"""
        # posts 新列
        posts_cols = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(posts)").fetchall()
        }
        post_new_cols = [
            ("user_id", "INTEGER REFERENCES users(user_id)"),
            ("view_count", "INTEGER NOT NULL DEFAULT 0"),
            ("collect_count", "INTEGER NOT NULL DEFAULT 0"),
            ("share_count", "INTEGER NOT NULL DEFAULT 0"),
            ("status", "TEXT NOT NULL DEFAULT 'published'"),
            ("updated_at", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col_name, col_def in post_new_cols:
            if col_name not in posts_cols:
                connection.execute(f"ALTER TABLE posts ADD COLUMN {col_name} {col_def}")

        # post_comments 新列
        comment_cols = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(post_comments)").fetchall()
        }
        if "user_id" not in comment_cols:
            connection.execute(
                "ALTER TABLE post_comments ADD COLUMN user_id INTEGER REFERENCES users(user_id)"
            )
        if "status" not in comment_cols:
            connection.execute(
                "ALTER TABLE post_comments ADD COLUMN status TEXT NOT NULL DEFAULT 'published'"
            )

        # 新索引（IF NOT EXISTS 安全）
        for idx_sql in [
            "CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id)",
            "CREATE INDEX IF NOT EXISTS idx_posts_board ON posts(board)",
            "CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments(post_id)",
            "CREATE INDEX IF NOT EXISTS idx_comments_parent ON post_comments(parent_comment_id)",
        ]:
            connection.execute(idx_sql)

        # user_collect 表（v2 新增）：post_store 查询侧 LEFT JOIN 依赖此表
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_collect (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(user_id),
                post_id    TEXT NOT NULL REFERENCES posts(post_id),
                created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
            """
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_collect_uid_pid"
            " ON user_collect(user_id, post_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_collect_pid ON user_collect(post_id)"
        )

    def _ensure_post_comment_featured_column(self, connection: Connection) -> None:
        """为旧库的 post_comments 表补齐精选评论标记列。"""

        columns = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(post_comments)").fetchall()
        }
        if "featured" not in columns:
            connection.execute(
                "ALTER TABLE post_comments ADD COLUMN featured INTEGER NOT NULL DEFAULT 0"
            )

    def _migrate_likes_user_id_to_integer(self, connection: Connection) -> None:
        """将 post_likes 和 comment_likes 的 user_id 列从 TEXT 迁移为 INTEGER。

        非数字 user_id（如旧游客 ID "web-1"）会记录警告后被丢弃，
        因为新 schema 要求 user_id 为 INTEGER。
        """
        import logging
        _logger = logging.getLogger(__name__)

        # post_likes
        info = connection.execute("PRAGMA table_info(post_likes)").fetchall()
        cols = {str(r["name"]): str(r["type"]).upper() for r in info}
        if "TEXT" in cols.get("user_id", ""):
            # 统计将被丢弃的非数字 user_id 行数
            dropped = connection.execute(
                "SELECT COUNT(*) FROM post_likes"
                " WHERE typeof(user_id)='text' AND user_id NOT GLOB '[0-9]*'"
            ).fetchone()[0]
            if dropped > 0:
                _logger.warning(
                    "迁移 post_likes.user_id TEXT→INTEGER：%d 条非数字旧 ID 将被丢弃",
                    dropped,
                )
            connection.executescript("""
                CREATE TABLE post_likes_new (
                    post_id TEXT NOT NULL, user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (post_id, user_id),
                    FOREIGN KEY(post_id) REFERENCES posts(post_id) ON DELETE CASCADE
                );
                INSERT INTO post_likes_new (post_id, user_id, created_at)
                    SELECT post_id, CAST(user_id AS INTEGER), created_at
                    FROM post_likes
                    WHERE typeof(user_id)='text' AND user_id GLOB '[0-9]*';
                DROP TABLE post_likes;
                ALTER TABLE post_likes_new RENAME TO post_likes;
            """)
        # comment_likes
        info = connection.execute("PRAGMA table_info(comment_likes)").fetchall()
        cols = {str(r["name"]): str(r["type"]).upper() for r in info}
        if "TEXT" in cols.get("user_id", ""):
            dropped = connection.execute(
                "SELECT COUNT(*) FROM comment_likes"
                " WHERE typeof(user_id)='text' AND user_id NOT GLOB '[0-9]*'"
            ).fetchone()[0]
            if dropped > 0:
                _logger.warning(
                    "迁移 comment_likes.user_id TEXT→INTEGER：%d 条非数字旧 ID 将被丢弃",
                    dropped,
                )
            connection.executescript("""
                CREATE TABLE comment_likes_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL, comment_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(comment_id) REFERENCES post_comments(comment_id) ON DELETE CASCADE
                );
                INSERT INTO comment_likes_new (user_id, comment_id, created_at)
                    SELECT CAST(user_id AS INTEGER), comment_id, created_at
                    FROM comment_likes
                    WHERE typeof(user_id)='text' AND user_id GLOB '[0-9]*';
                DROP TABLE comment_likes;
                ALTER TABLE comment_likes_new RENAME TO comment_likes;
                CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid
                    ON comment_likes(user_id, comment_id);
            """)

    def _seed_post_changed(
        self,
        existing: Row,
        seed_row: tuple[str, str, str, str, str, str, int, int, int | None],
    ) -> bool:
        """比较所有由种子文件托管的帖子基础字段。"""

        post_id, board, title, content, author_name, created_at, like_count, comment_count, user_id = seed_row
        existing_user_id = existing["user_id"]
        if existing_user_id is not None:
            existing_user_id = int(existing_user_id)
        return (
            str(existing["post_id"]) != post_id
            or str(existing["board"]) != board
            or str(existing["title"]) != title
            or str(existing["content"]) != content
            or str(existing["author_name"]) != author_name
            or str(existing["created_at"]) != created_at
            or int(existing["like_count"]) != like_count
            or int(existing["comment_count"]) != comment_count
            or existing_user_id != user_id
        )

    def _seed_post_was_deleted(self, connection: Connection, post_id: str) -> bool:
        """Return whether a configured seed post was explicitly deleted."""

        row = connection.execute(
            "SELECT 1 FROM post_seed_deletions WHERE post_id = ?",
            (post_id,),
        ).fetchone()
        return row is not None

    def _is_configured_seed_post(self, post_id: str) -> bool:
        """Return whether the current seed file owns the given post ID."""

        try:
            seed_data = self._load_seed_data()
        except (FileNotFoundError, ValueError):
            return False
        return any(row[0] == post_id for row in seed_data.posts)

    def _available_seed_id(
        self,
        connection: Connection,
        preferred_id: str,
        *,
        table: str,
        column: str,
    ) -> str:
        """Return preferred ID or a deterministic suffixed ID when occupied."""

        candidate = preferred_id
        suffix = 2
        while self._id_exists(connection, table=table, column=column, value=candidate):
            candidate = f"{preferred_id}-seed-{suffix}"
            suffix += 1
        return candidate

    def _id_exists(self, connection: Connection, *, table: str, column: str, value: str) -> bool:
        """Return whether a known seed table already contains the given ID."""

        if (table, column) not in {
            ("posts", "post_id"),
            ("post_comments", "comment_id"),
        }:
            raise ValueError("Unsupported seed ID lookup.")
        row = connection.execute(
            f"SELECT 1 FROM {table} WHERE {column} = ?",
            (value,),
        ).fetchone()
        return row is not None

    def _connect(self) -> Connection:
        """Create one SQLite connection with row access enabled."""

        database_path = self._config.app_sqlite_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect(database_path)
        connection.row_factory = Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _load_seed_data(self) -> SeedData:
        """Load demo posts and comments from the configured JSON seed file."""

        path = self._config.post_seed_data_path
        payload = self._read_seed_payload(path)
        posts = self._parse_seed_posts(path, payload.get("posts"))
        comments = self._parse_seed_comments(path, payload.get("comments"))
        return SeedData(posts=posts, comments=comments)

    def _read_seed_payload(self, path: Path) -> dict:
        """Read and decode the JSON seed file with a path-rich error."""

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"Post seed data file not found: {path}") from exc
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid post seed JSON at {path}: {exc.msg}") from exc
        if not isinstance(payload, dict):
            raise ValueError(f"Post seed data at {path} must be a JSON object.")
        return payload

    def _parse_seed_posts(
        self,
        path: Path,
        raw_posts: object,
    ) -> list[tuple[str, str, str, str, str, str, int, int]]:
        """Validate seed post objects and convert them to insert tuples."""

        if not isinstance(raw_posts, list):
            raise ValueError(f"Post seed data at {path} must contain a posts list.")
        return [
            (
                self._seed_text(row, "posts", index, "post_id", path),
                self._seed_text(row, "posts", index, "board", path),
                self._seed_text(row, "posts", index, "title", path),
                self._seed_text(row, "posts", index, "content", path),
                self._seed_text(row, "posts", index, "author_name", path),
                self._seed_text(row, "posts", index, "created_at", path),
                self._seed_int(row, "posts", index, "like_count", path),
                self._seed_int(row, "posts", index, "comment_count", path),
                self._seed_optional_user_id(row, "posts", index, "user_id", path),
            )
            for index, row in enumerate(raw_posts)
        ]

    def _parse_seed_comments(
        self,
        path: Path,
        raw_comments: object,
    ) -> list[tuple[str, str, str | None, str, str, str, int]]:
        """Validate seed comment objects and convert them to insert tuples."""

        if not isinstance(raw_comments, list):
            raise ValueError(f"Post seed data at {path} must contain a comments list.")
        return [
            (
                self._seed_text(row, "comments", index, "comment_id", path),
                self._seed_text(row, "comments", index, "post_id", path),
                self._seed_optional_text(row, "comments", index, "parent_comment_id", path),
                self._seed_text(row, "comments", index, "author_name", path),
                self._seed_text(row, "comments", index, "content", path),
                self._seed_text(row, "comments", index, "created_at", path),
                self._seed_int(row, "comments", index, "like_count", path),
            )
            for index, row in enumerate(raw_comments)
        ]

    def _seed_text(
        self,
        row: object,
        section: str,
        index: int,
        key: str,
        path: Path,
    ) -> str:
        """Read a required string field from one seed object."""

        mapping = self._seed_mapping(row, section, index, path)
        value = mapping.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"Post seed {section}[{index}].{key} at {path} must be a non-empty string.")
        return value

    def _seed_optional_text(
        self,
        row: object,
        section: str,
        index: int,
        key: str,
        path: Path,
    ) -> str | None:
        """Read an optional string field from one seed object."""

        mapping = self._seed_mapping(row, section, index, path)
        value = mapping.get(key)
        if value is None:
            return None
        if not isinstance(value, str) or not value:
            raise ValueError(f"Post seed {section}[{index}].{key} at {path} must be null or a non-empty string.")
        return value

    def _seed_optional_user_id(
        self,
        row: object,
        section: str,
        index: int,
        key: str,
        path: Path,
    ) -> int | None:
        """Read an optional user_id field from one seed object (null or positive int)."""

        mapping = self._seed_mapping(row, section, index, path)
        value = mapping.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(
                f"Post seed {section}[{index}].{key} at {path} must be null or a positive integer."
            )
        return value

    def _seed_int(
        self,
        row: object,
        section: str,
        index: int,
        key: str,
        path: Path,
    ) -> int:
        """Read a non-negative integer field from one seed object."""

        mapping = self._seed_mapping(row, section, index, path)
        value = mapping.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"Post seed {section}[{index}].{key} at {path} must be a non-negative integer.")
        return value

    def _seed_mapping(self, row: object, section: str, index: int, path: Path) -> dict:
        """Return one seed item as a mapping or raise a targeted error."""

        if not isinstance(row, dict):
            raise ValueError(f"Post seed {section}[{index}] at {path} must be an object.")
        return row

    def _post_exists(self, connection: Connection, post_id: str) -> bool:
        """Return whether the post exists."""

        row = connection.execute(
            "SELECT 1 FROM posts WHERE post_id = ?",
            (post_id,),
        ).fetchone()
        return row is not None

    def _interaction_state(
        self, connection: Connection, post_id: str, user_id: int,
        is_new_like: bool = False,
    ) -> PostInteractionState:
        """Read counters and liked state for one post/user pair."""

        row = connection.execute(
            """
            SELECT posts.post_id, posts.like_count, posts.collect_count, posts.comment_count,
                   (
                       SELECT COUNT(*)
                       FROM post_comments AS comments
                       WHERE comments.post_id = posts.post_id
                   ) AS actual_comment_count,
                   CASE WHEN likes.user_id IS NOT NULL THEN 1 ELSE 0 END AS liked_by_me,
                   CASE WHEN collects.user_id IS NOT NULL THEN 1 ELSE 0 END AS collected_by_me
            FROM posts
            LEFT JOIN post_likes AS likes
                ON likes.post_id = posts.post_id
               AND likes.user_id = ?
            LEFT JOIN user_collect AS collects
                ON collects.post_id = posts.post_id
               AND collects.user_id = ?
            WHERE posts.post_id = ?
            """,
            (user_id, user_id, post_id),
        ).fetchone()
        return PostInteractionState(
            post_id=str(row["post_id"]),
            like_count=int(row["like_count"]),
            comment_count=int(row["actual_comment_count"]),
            collect_count=int(row["collect_count"]),
            liked_by_me=bool(row["liked_by_me"]),
            collected_by_me=bool(row["collected_by_me"]),
            is_new_like=is_new_like,
        )

    def mark_comments_featured(
        self,
        comment_ids: list[str],
        *,
        featured: bool = True,
    ) -> int:
        """批量标记 / 取消精选评论。返回受影响行数（不存在的 id 自动忽略）。"""

        if not comment_ids:
            return 0
        self._ensure_schema()
        flag = 1 if featured else 0
        placeholders = ",".join("?" * len(comment_ids))
        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE post_comments SET featured = ? WHERE comment_id IN ({placeholders})",
                [flag, *comment_ids],
            )
            return int(cursor.rowcount or 0)

    def _comment_select_sql(self, *, where: str) -> str:
        """Build the shared comment select with per-user liked state."""

        return f"""
            SELECT comments.comment_id, comments.post_id, comments.parent_comment_id,
                   comments.author_name, comments.user_id AS author_user_id,
                   comments.content, comments.created_at,
                   comments.like_count, comments.featured,
                   CASE
                       WHEN ? IS NOT NULL AND likes.user_id IS NOT NULL THEN 1
                       ELSE 0
                   END AS liked_by_me,
                   (
                       SELECT COUNT(*)
                       FROM post_comments AS replies
                       WHERE replies.parent_comment_id = comments.comment_id
                   ) AS reply_count
            FROM post_comments AS comments
            LEFT JOIN comment_likes AS likes
                ON likes.comment_id = comments.comment_id
               AND likes.user_id = ?
            WHERE {where}
        """

    def _comment_order_sql(self, sort: str) -> str:
        """Return comment ordering SQL for the public sort option.

        精选评论始终置顶（featured DESC 在最前），其它字段按 sort 决定。
        """

        if sort == "latest":
            return (
                " ORDER BY comments.featured DESC, comments.created_at DESC,"
                " comments.comment_id ASC"
            )
        return (
            " ORDER BY comments.featured DESC, comments.like_count DESC,"
            " comments.created_at DESC, comments.comment_id ASC"
        )

    def _comment_row(
        self,
        connection: Connection,
        comment_id: str,
        *,
        post_id: str | None = None,
        user_id: str | None = None,
    ) -> Row | None:
        """Return one comment row with optional post and user filters."""

        where = "comments.comment_id = ?"
        params: list[str | None] = [user_id, user_id, comment_id]
        if post_id is not None:
            where += " AND comments.post_id = ?"
            params.append(post_id)
        return connection.execute(self._comment_select_sql(where=where), params).fetchone()

    def _comment_interaction_state(
        self, connection: Connection, comment_id: str, user_id: int
    ) -> PostCommentInteractionState:
        """Read counters and liked state for one comment/user pair."""

        row = connection.execute(
            """
            SELECT comments.comment_id, comments.post_id, comments.like_count,
                   CASE WHEN likes.user_id IS NOT NULL THEN 1 ELSE 0 END AS liked_by_me
            FROM post_comments AS comments
            LEFT JOIN comment_likes AS likes
                ON likes.comment_id = comments.comment_id
               AND likes.user_id = ?
            WHERE comments.comment_id = ?
            """,
            (user_id, comment_id),
        ).fetchone()
        return PostCommentInteractionState(
            comment_id=str(row["comment_id"]),
            post_id=str(row["post_id"]),
            like_count=int(row["like_count"]),
            liked_by_me=bool(row["liked_by_me"]),
        )

    def _actual_comment_count(self, connection: Connection, post_id: str) -> int:
        """Return the source-of-truth comment count for one post."""

        row = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM post_comments
            WHERE post_id = ?
            """,
            (post_id,),
        ).fetchone()
        return int(row["count"])

    def _row_to_comment(
        self,
        row: Row,
        *,
        replies: list[PostCommentRecord],
        post_comment_count: int | None = None,
    ) -> PostCommentRecord:
        """Convert one database row into a comment record."""

        parent = row["parent_comment_id"]
        # 读取评论作者用户 ID（可能为 NULL，旧数据没有）
        author_user_id_raw = row["author_user_id"]
        author_user_id = int(author_user_id_raw) if author_user_id_raw is not None else None
        return PostCommentRecord(
            comment_id=str(row["comment_id"]),
            post_id=str(row["post_id"]),
            parent_comment_id=str(parent) if parent is not None else None,
            author_name=str(row["author_name"]),
            author_user_id=author_user_id,
            content=str(row["content"]),
            created_at=str(row["created_at"]),
            like_count=int(row["like_count"]),
            liked_by_me=bool(row["liked_by_me"]),
            reply_count=int(row["reply_count"]),
            replies=replies,
            post_comment_count=post_comment_count,
            featured=bool(row["featured"]) if "featured" in row.keys() else False,
        )

    def _author_name_for_user(self, user_id: str) -> str:
        """Look up the display name from the users table; fall back to raw user_id."""

        normalized = user_id.strip()
        if not normalized:
            return "校园同学"

        # Try to resolve from users table (user_id is the string form of the PK)
        try:
            uid = int(normalized)
        except (ValueError, TypeError):
            return normalized  # legacy free-text user_id — keep as-is

        try:
            from app.persistence.user_store import user_store

            user = user_store.get_by_id(uid)
            if user is not None:
                return user.display_name or user.username
        except Exception:
            pass  # DB not ready or other error — use raw value

        return normalized

    def _row_to_post(self, row: Row) -> PostRecord:
        """Convert one database row into a post record."""

        author_user_id = str(row["author_user_id"]) if row["author_user_id"] is not None else None
        stored_name = str(row["author_name"])
        # Try live resolution for stored numeric IDs
        if author_user_id is not None:
            resolved = self._author_name_for_user(author_user_id)
        else:
            resolved = stored_name

        return PostRecord(
            post_id=str(row["post_id"]),
            board=str(row["board"]),
            title=str(row["title"]),
            content=str(row["content"]),
            author_name=resolved if resolved != author_user_id else stored_name,
            author_user_id=author_user_id,
            created_at=str(row["created_at"]),
            like_count=int(row["like_count"]),
            comment_count=int(row["comment_count"]),
            collect_count=int(row["collect_count"]),
            liked_by_me=bool(row["liked_by_me"]),
            collected_by_me=bool(row["collected_by_me"]),
        )


post_store = PostStore()
