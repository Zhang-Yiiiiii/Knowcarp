"""SQLite persistence for minimal post feed and post interactions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from sqlite3 import Connection, Row, connect
from uuid import uuid4

from app.config import Settings, settings


@dataclass(frozen=True)
class PostRecord:
    """A post row with user-specific interaction state."""

    post_id: str
    board: str
    title: str
    content: str
    author_name: str
    created_at: str
    like_count: int
    comment_count: int
    liked_by_me: bool


@dataclass(frozen=True)
class PostInteractionState:
    """Latest counters after a post interaction."""

    post_id: str
    like_count: int
    comment_count: int
    liked_by_me: bool


@dataclass(frozen=True)
class PostCommentRecord:
    """A post comment row with user-specific liked state and replies."""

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


@dataclass(frozen=True)
class PostCommentInteractionState:
    """Latest counters after a comment interaction."""

    comment_id: str
    post_id: str
    like_count: int
    liked_by_me: bool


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
                       posts.author_name, posts.created_at, posts.like_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN ? IS NOT NULL AND likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me
                FROM posts
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                ORDER BY posts.created_at DESC, posts.like_count DESC, posts.post_id ASC
                LIMIT ?
                """,
                (user_id, user_id, max(1, int(limit))),
            ).fetchall()
        return [self._row_to_post(row) for row in rows]

    def get_post(self, post_id: str, *, user_id: str | None = None) -> PostRecord | None:
        """Return one post with per-user liked state, or None when missing."""

        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT posts.post_id, posts.board, posts.title, posts.content,
                       posts.author_name, posts.created_at, posts.like_count,
                       (
                           SELECT COUNT(*)
                           FROM post_comments AS comments
                           WHERE comments.post_id = posts.post_id
                       ) AS comment_count,
                       CASE
                           WHEN ? IS NOT NULL AND likes.user_id IS NOT NULL THEN 1
                           ELSE 0
                       END AS liked_by_me
                FROM posts
                LEFT JOIN post_likes AS likes
                    ON likes.post_id = posts.post_id
                   AND likes.user_id = ?
                WHERE posts.post_id = ?
                """,
                (user_id, user_id, post_id),
            ).fetchone()
        return self._row_to_post(row) if row is not None else None

    def like_post(self, post_id: str, *, user_id: str) -> PostInteractionState | None:
        """Like one post for a user and return the latest counters."""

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
            if cursor.rowcount:
                connection.execute(
                    """
                    UPDATE posts
                    SET like_count = like_count + 1
                    WHERE post_id = ?
                    """,
                    (post_id,),
                )
            return self._interaction_state(connection, post_id, user_id)

    def unlike_post(self, post_id: str, *, user_id: str) -> PostInteractionState | None:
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
                connection.execute(
                    """
                    UPDATE posts
                    SET like_count = MAX(0, like_count - 1)
                    WHERE post_id = ?
                    """,
                    (post_id,),
                )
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
        user_id: str,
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
                    comment_id, post_id, parent_comment_id, author_name,
                    content, created_at, like_count
                ) VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    comment_id,
                    post_id,
                    parent_comment_id,
                    self._author_name_for_user(user_id),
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
        self, post_id: str, comment_id: str, *, user_id: str
    ) -> PostCommentInteractionState | None:
        """Like one comment for a user and return latest counters."""

        self._ensure_schema()
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            if self._comment_row(connection, comment_id, post_id=post_id) is None:
                return None
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO post_comment_likes (comment_id, user_id, created_at)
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
        self, post_id: str, comment_id: str, *, user_id: str
    ) -> PostCommentInteractionState | None:
        """Remove one user's comment like and return latest counters."""

        self._ensure_schema()
        with self._connect() as connection:
            if self._comment_row(connection, comment_id, post_id=post_id) is None:
                return None
            cursor = connection.execute(
                """
                DELETE FROM post_comment_likes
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

    def _ensure_schema(self) -> None:
        """Create post tables and seed demo campus posts once per process."""

        if self._schema_ready:
            return

        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS posts (
                    post_id TEXT PRIMARY KEY,
                    board TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    author_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    like_count INTEGER NOT NULL DEFAULT 0,
                    comment_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS post_likes (
                    post_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (post_id, user_id),
                    FOREIGN KEY(post_id)
                        REFERENCES posts(post_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS post_comments (
                    comment_id TEXT PRIMARY KEY,
                    post_id TEXT NOT NULL,
                    parent_comment_id TEXT,
                    author_name TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    like_count INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY(post_id)
                        REFERENCES posts(post_id)
                        ON DELETE CASCADE,
                    FOREIGN KEY(parent_comment_id)
                        REFERENCES post_comments(comment_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS post_comment_likes (
                    comment_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (comment_id, user_id),
                    FOREIGN KEY(comment_id)
                        REFERENCES post_comments(comment_id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_posts_feed_order
                ON posts(created_at DESC, like_count DESC);

                CREATE INDEX IF NOT EXISTS idx_post_comments_post_parent
                ON post_comments(post_id, parent_comment_id, like_count DESC, created_at DESC);
                """
            )
            count = connection.execute("SELECT COUNT(*) AS count FROM posts").fetchone()
            if int(count["count"]) == 0:
                connection.executemany(
                    """
                    INSERT INTO posts (
                        post_id, board, title, content, author_name,
                        created_at, like_count, comment_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._seed_rows(),
                )
            comment_count = connection.execute(
                "SELECT COUNT(*) AS count FROM post_comments"
            ).fetchone()
            if int(comment_count["count"]) == 0:
                connection.executemany(
                    """
                    INSERT INTO post_comments (
                        comment_id, post_id, parent_comment_id, author_name,
                        content, created_at, like_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._seed_comment_rows(),
                )

        self._schema_ready = True

    def _connect(self) -> Connection:
        """Create one SQLite connection with row access enabled."""

        database_path = self._config.app_sqlite_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect(database_path)
        connection.row_factory = Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _seed_rows(self) -> list[tuple[str, str, str, str, str, str, int, int]]:
        """Return deterministic seed posts for local development and demos."""

        base = datetime(2026, 5, 22, 9, 0, tzinfo=UTC)
        return [
            (
                "post-library-seat",
                "library",
                "期末周图书馆座位预约和离馆提醒汇总",
                "期末周建议提前在图书馆预约系统查看座位余量。离馆超过规定时间可能释放座位，晚间闭馆前请带走个人物品，避免影响第二天入馆。",
                "图书馆向导",
                (base + timedelta(hours=3)).isoformat(),
                104,
                18,
            ),
            (
                "post-service-print",
                "service",
                "校园跑腿和打印材料怎么更省时间？",
                "打印材料前先确认文件格式和页数，尽量避开课前十分钟的高峰时段。需要跑腿取件时，建议写清楼栋、取件码和截止时间。",
                "校园跑腿通",
                (base + timedelta(hours=2)).isoformat(),
                128,
                24,
            ),
            (
                "post-dorm-repair",
                "dorm",
                "宿舍水电报修入口和处理时段整理",
                "宿舍水电问题优先通过后勤报修入口提交，描述清楚楼栋、房号和故障现象。紧急漏水或用电安全问题应同步联系宿管。",
                "宿舍互助员",
                (base + timedelta(hours=1)).isoformat(),
                73,
                12,
            ),
        ]

    def _seed_comment_rows(self) -> list[tuple[str, str, str | None, str, str, str, int]]:
        """Return deterministic seed comments and replies for local demos."""

        base = datetime(2026, 5, 22, 13, 0, tzinfo=UTC)
        return [
            (
                "comment-matchmaking-1",
                "post-library-seat",
                None,
                "研一吃瓜群众",
                "这条件写得好认真哈哈哈，感觉室友本人应该挺靠谱，蹲一个后续。",
                (base + timedelta(minutes=11)).isoformat(),
                18,
            ),
            (
                "comment-matchmaking-1-reply-1",
                "post-library-seat",
                "comment-matchmaking-1",
                "楼主",
                "是真的靠谱，我只是负责把关，不包分配成功哈哈。",
                (base + timedelta(minutes=12)).isoformat(),
                9,
            ),
            (
                "comment-matchmaking-2",
                "post-library-seat",
                None,
                "五山路过",
                "华工本校研一举手，羽毛球和 Citywalk 都可以，但身高差一点点是不是直接出局。",
                (base + timedelta(minutes=13)).isoformat(),
                14,
            ),
            (
                "comment-matchmaking-2-reply-1",
                "post-library-seat",
                "comment-matchmaking-2",
                "楼主",
                "身高是她的硬性偏好啦，不过可以先看自我介绍和眼缘。",
                (base + timedelta(minutes=14)).isoformat(),
                7,
            ),
            (
                "comment-matchmaking-3",
                "post-library-seat",
                None,
                "狗党集合",
                "看到喜欢小动物和狗党直接加分，圈子简单也很加分。",
                (base + timedelta(minutes=15)).isoformat(),
                12,
            ),
            (
                "comment-matchmaking-3-reply-1",
                "post-library-seat",
                "comment-matchmaking-3",
                "同是狗党",
                "同感，能一起遛狗和探店真的很适合从朋友开始。",
                (base + timedelta(minutes=16)).isoformat(),
                5,
            ),
            (
                "comment-matchmaking-4",
                "post-library-seat",
                None,
                "中大围观",
                "中大也在范围内吗，感觉这个要求写得比很多相亲帖清楚多了。",
                (base + timedelta(minutes=17)).isoformat(),
                10,
            ),
            (
                "comment-matchmaking-5",
                "post-library-seat",
                None,
                "情绪稳定很重要",
                "“情绪稳定三观正”这条必须顶，研究生阶段真的很看重沟通方式。",
                (base + timedelta(minutes=18)).isoformat(),
                16,
            ),
            (
                "comment-library-seat-1",
                "post-library-seat",
                None,
                "林同学",
                "晚高峰预约系统偶尔会卡，建议提前十分钟查看座位余量。",
                (base + timedelta(minutes=1)).isoformat(),
                5,
            ),
            (
                "comment-library-seat-1-reply-1",
                "post-library-seat",
                "comment-library-seat-1",
                "陈同学",
                "对，我上周也是提前预约才抢到靠窗位置。",
                (base + timedelta(minutes=2)).isoformat(),
                2,
            ),
            (
                "comment-service-print-1",
                "post-service-print",
                None,
                "打印店常客",
                "PDF 提前转好格式会省很多排队沟通时间。",
                (base + timedelta(minutes=3)).isoformat(),
                4,
            ),
            (
                "comment-dorm-repair-1",
                "post-dorm-repair",
                None,
                "生活委员",
                "紧急漏水一定要同步找宿管，线上报修可能没那么快。",
                (base + timedelta(minutes=4)).isoformat(),
                3,
            ),
        ]

    def _post_exists(self, connection: Connection, post_id: str) -> bool:
        """Return whether the post exists."""

        row = connection.execute(
            "SELECT 1 FROM posts WHERE post_id = ?",
            (post_id,),
        ).fetchone()
        return row is not None

    def _interaction_state(
        self, connection: Connection, post_id: str, user_id: str
    ) -> PostInteractionState:
        """Read counters and liked state for one post/user pair."""

        row = connection.execute(
            """
            SELECT posts.post_id, posts.like_count, posts.comment_count,
                   (
                       SELECT COUNT(*)
                       FROM post_comments AS comments
                       WHERE comments.post_id = posts.post_id
                   ) AS actual_comment_count,
                   CASE WHEN likes.user_id IS NOT NULL THEN 1 ELSE 0 END AS liked_by_me
            FROM posts
            LEFT JOIN post_likes AS likes
                ON likes.post_id = posts.post_id
               AND likes.user_id = ?
            WHERE posts.post_id = ?
            """,
            (user_id, post_id),
        ).fetchone()
        return PostInteractionState(
            post_id=str(row["post_id"]),
            like_count=int(row["like_count"]),
            comment_count=int(row["actual_comment_count"]),
            liked_by_me=bool(row["liked_by_me"]),
        )

    def _comment_select_sql(self, *, where: str) -> str:
        """Build the shared comment select with per-user liked state."""

        return f"""
            SELECT comments.comment_id, comments.post_id, comments.parent_comment_id,
                   comments.author_name, comments.content, comments.created_at,
                   comments.like_count,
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
            LEFT JOIN post_comment_likes AS likes
                ON likes.comment_id = comments.comment_id
               AND likes.user_id = ?
            WHERE {where}
        """

    def _comment_order_sql(self, sort: str) -> str:
        """Return comment ordering SQL for the public sort option."""

        if sort == "latest":
            return " ORDER BY comments.created_at DESC, comments.comment_id ASC"
        return (
            " ORDER BY comments.like_count DESC, comments.created_at DESC,"
            " comments.comment_id ASC"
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
        self, connection: Connection, comment_id: str, user_id: str
    ) -> PostCommentInteractionState:
        """Read counters and liked state for one comment/user pair."""

        row = connection.execute(
            """
            SELECT comments.comment_id, comments.post_id, comments.like_count,
                   CASE WHEN likes.user_id IS NOT NULL THEN 1 ELSE 0 END AS liked_by_me
            FROM post_comments AS comments
            LEFT JOIN post_comment_likes AS likes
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
        return PostCommentRecord(
            comment_id=str(row["comment_id"]),
            post_id=str(row["post_id"]),
            parent_comment_id=str(parent) if parent is not None else None,
            author_name=str(row["author_name"]),
            content=str(row["content"]),
            created_at=str(row["created_at"]),
            like_count=int(row["like_count"]),
            liked_by_me=bool(row["liked_by_me"]),
            reply_count=int(row["reply_count"]),
            replies=replies,
            post_comment_count=post_comment_count,
        )

    def _author_name_for_user(self, user_id: str) -> str:
        """Derive a stable display name until real user profiles exist."""

        normalized = user_id.strip()
        return normalized if normalized else "校园同学"

    def _row_to_post(self, row: Row) -> PostRecord:
        """Convert one database row into a post record."""

        return PostRecord(
            post_id=str(row["post_id"]),
            board=str(row["board"]),
            title=str(row["title"]),
            content=str(row["content"]),
            author_name=str(row["author_name"]),
            created_at=str(row["created_at"]),
            like_count=int(row["like_count"]),
            comment_count=int(row["comment_count"]),
            liked_by_me=bool(row["liked_by_me"]),
        )


post_store = PostStore()
