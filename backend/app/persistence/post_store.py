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


@dataclass(frozen=True)
class PostEventRecord:
    """A tracked post behavior event used by online recommendation."""

    post_id: str
    user_id: str
    event_type: str
    scene: str
    dwell_ms: int | None
    created_at: str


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
                """
            )
            inserted_post_ids = self._seed_missing_posts(connection)
            self._seed_comments_for_posts(connection, inserted_post_ids)

        self._schema_ready = True

    def _seed_missing_posts(self, connection: Connection) -> dict[str, str]:
        """Insert missing demo posts by title and return original-to-actual IDs."""

        inserted_post_ids: dict[str, str] = {}
        for row in self._seed_rows():
            post_id, board, title, content, author_name, created_at, like_count, comment_count = row
            if self._post_title_exists(connection, title):
                continue
            actual_post_id = self._available_seed_id(connection, post_id, table="posts", column="post_id")
            connection.execute(
                """
                INSERT INTO posts (
                    post_id, board, title, content, author_name,
                    created_at, like_count, comment_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    actual_post_id,
                    board,
                    title,
                    content,
                    author_name,
                    created_at,
                    like_count,
                    comment_count,
                ),
            )
            inserted_post_ids[post_id] = actual_post_id
        return inserted_post_ids

    def _seed_comments_for_posts(
        self, connection: Connection, inserted_post_ids: dict[str, str]
    ) -> None:
        """Insert demo comments only for posts inserted during this schema pass."""

        if not inserted_post_ids:
            return

        comment_id_map: dict[str, str] = {}
        for row in self._seed_comment_rows():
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

    def _post_title_exists(self, connection: Connection, title: str) -> bool:
        """Return whether a post with the demo title already exists."""

        row = connection.execute(
            "SELECT 1 FROM posts WHERE title = ?",
            (title,),
        ).fetchone()
        return row is not None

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

    def _seed_rows(self) -> list[tuple[str, str, str, str, str, str, int, int]]:
        """Return deterministic seed posts for local development and demos."""

        return [
            (
                "post-library-seat",
                "social",
                "华工帮室友对象（女生）",
                (
                    "【关于我室友#处对象 #华南理工大学 #恋爱#大学生交友 #硕士研究生 #小红书分配对象  】\n"
                    "✔ISFJ女生，华工研一在读，家在南方某省会，身高165cm。\n"
                    "✔比较乐观，对朋友熟人抽象，遇事有自己的主见，也会听取意见。在外遇i则e。\n"
                    "✔喜欢旅行逛街Citywalk，阅读，探店好吃的😋喜欢运动，偶尔羽毛球，网球学习中。"
                    "对乐高、微缩世界等萌物很感兴趣。喜欢小动物，狗党。圈子简单，交往朋友基本都是女生。\n"
                    "【希望你】\n"
                    "✔华工本校/中大在读，身高175➕（以下勿扰），干净清爽，随眼缘，微卡颜\n"
                    "✔不抽烟🚫有运动习惯，生活自律，有个人爱好更佳～\n"
                    "✔情绪稳定三观正，对人对事认真\n\n"
                    "[仙女棒unlock]可私信自我介绍先⭐，合适的话可以互换照片，可以从朋友做起～我帮忙把关"
                ),
                "帮室友把关",
                "2026-05-22T12:00:00+00:00",
                105,
                9,
            ),
            (
                "post-service-print",
                "service",
                "在华工，风也替我们慢下来",
                (
                    "我第一次注意到 Z，是在一个傍晚。\n\n"
                    "那天广州的风很轻，教学楼外的树影被夕阳拉得很长，像一封没写完的信。"
                    "我抱着刚打印好的实验报告走进图书馆，纸张还带着一点热。"
                    "就在那时，她坐在椅子上，微微低着头，"
                    "认真看一本泛黄的书。\n\n"
                    "我不知道为什么会记住那个画面。也许是她把碎发别到耳后的动作太温柔，"
                    "也许是她抬头看见我时，眼睛里有一种很安静的光。后来我才知道，"
                    "有些人出现在生命里，不是轰轰烈烈地闯进来，而是像傍晚的风，"
                    "轻轻一吹，心里的某个地方就再也回不到从前了。\n\n"
                    "我们真正熟起来，是从一次很普通的同行开始。\n\n"
                    "那晚下课后突然下雨，我没带伞，站在楼下犹豫要不要冲回宿舍。"
                    "她从身后走过来，问我：“你也去饭堂吗？”我点头，她就把伞往我这边偏了一点。"
                    "伞其实不大，两个人走得很近，我甚至能听见雨点落在伞面上的声音，"
                    "也能听见自己心跳得有点不争气。\n\n"
                    "从那以后，我们开始一起吃饭、一起在图书馆占座、一起沿着校园里的路慢慢走。"
                    "她喜欢把奶茶喝到一半就说太甜，然后又舍不得扔；她看书时会无意识地皱眉，"
                    "像是在和世界上最难解的题较劲；她笑起来的时候，会让我觉得那些赶不完的作业、"
                    "糟糕的天气、深夜的焦虑，都没有那么难熬。\n\n"
                    "我最喜欢的是我们晚饭后散步的时刻。\n\n"
                    "华工的夜晚很适合藏心事。路灯一盏一盏亮起来，操场上传来跑步的脚步声，"
                    "远处有人背单词，有人骑车经过，有人匆匆赶去实验室。我们就在人群和夜色之间并肩走着，"
                    "聊课程，聊未来，聊一些很小很小的事。她说她其实也会害怕，害怕努力没有结果，"
                    "害怕毕业后大家各奔东西，害怕自己不够好。\n\n"
                    "我当时没有说什么漂亮话，只是很想告诉她：你已经很好了，"
                    "好到我每次见你，都觉得这个校园比昨天更值得喜欢一点。\n\n"
                    "后来在一个并不完美的晚上。\n\n"
                    "没有鲜花，也没有精心设计的场景。那天我们从图书馆出来，风有点凉，"
                    "她走在我旁边，问我为什么一路都不说话。我停下来，看着她，脑子里准备过很多遍的话忽然全乱了。"
                    "最后只说了一句：“Z，我好像真的很喜欢你。”"
                    "她愣了一下，低头笑了。\n\n"
                    "那一刻，我觉得整个华工都安静了。晚风、树叶、远处的车声，好像都在等她回答。"
                    "她轻轻问我：“那你以后会不会也陪我走很久？”\n\n"
                    "我说：“会。只要你愿意。”\n\n"
                    "现在想起来，我们的故事其实没有多么惊天动地。它只是发生在一次次下课后的等待里，"
                    "发生在饭堂排队时多买的一份糖水里，发生在图书馆隔着桌子抬头对视的瞬间里，"
                    "发生在校园路灯下慢慢拉近的影子里。\n\n"
                    "可我偏偏觉得，这就是最好的爱情。\n\n"
                    "不是所有喜欢都需要被写成盛大的誓言。有些喜欢，是我记得你的一切，"
                    "记得你复习累了会想喝热的，记得你说过想在毕业前把校园的每一条路都走一遍。"
                    "是我在人很多的时候也能一眼找到你，是我明明还有很多事要忙，"
                    "却还是想先问一句：“你今天过得好吗？”\n\n"
                    "如果很多年后再想起华工，我大概不会先想起某一门课、某一次考试、某个匆忙的ddl。\n\n"
                    "我会想起 Z。\n\n"
                    "想起那个雨天，她把伞偏向我的一瞬间。想起她笑着喊我名字的声音。"
                    "想起我们在校园里走过的路，想起那些普通到不能再普通、却因为她而闪闪发亮的日子。\n\n"
                    "原来青春里最动人的事，不是我在华工遇见了爱情。\n\n"
                    "而是我在华工遇见了她。"
                ),
                "我生活你主演",
                "2026-05-20T11:00:00+00:00",
                286,
                12,
            ),
            (
                "post-dorm-repair",
                "dorm",
                "宿舍水电报修入口和处理时段整理",
                "宿舍水电问题优先通过后勤报修入口提交，描述清楚楼栋、房号和故障现象。紧急漏水或用电安全问题应同步联系宿管。",
                "宿舍互助员",
                "2026-05-22T10:00:00+00:00",
                73,
                1,
            ),
        ]

    def _seed_comment_rows(self) -> list[tuple[str, str, str | None, str, str, str, int]]:
        """Return deterministic seed comments and replies for local demos."""

        base = datetime(2026, 5, 22, 13, 0, tzinfo=UTC)
        return [
            (
                "comment-service-print-1",
                "post-service-print",
                None,
                "南校区夜跑人",
                "雨伞那里太有画面感了。",
                (base + timedelta(minutes=3)).isoformat(),
                41,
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
            (
                "comment-service-print-1-reply-1",
                "post-service-print",
                "comment-service-print-1",
                "楼主",
                "那天雨声真的很清楚，我到现在都记得她把伞往我这边偏的样子。",
                (base + timedelta(minutes=4)).isoformat(),
                18,
            ),
            (
                "comment-service-print-2",
                "post-service-print",
                None,
                "路灯",
                "“每次看到你，我都想把今天过得更认真一点”这句好真，祝你们一直走下去。",
                (base + timedelta(minutes=5)).isoformat(),
                36,
            ),
            (
                "comment-service-print-2-reply-1",
                "post-service-print",
                "comment-service-print-2",
                "楼主",
                "谢谢，也希望所有认真生活的人都能遇到让自己变温柔的人。",
                (base + timedelta(minutes=6)).isoformat(),
                15,
            ),
            (
                "comment-service-print-3",
                "post-service-print",
                None,
                "图书馆靠窗位",
                "华工图书馆、饭堂、路灯全都有了，普通日常写得比盛大表白还动人。",
                (base + timedelta(minutes=7)).isoformat(),
                33,
            ),
            (
                "comment-service-print-4",
                "post-service-print",
                None,
                "ddl还没写完",
                "看到 ddl 和组会突然代入了，恋爱能把很累的一天照亮一点就很珍贵。",
                (base + timedelta(minutes=8)).isoformat(),
                29,
            ),
            (
                "comment-service-print-5",
                "post-service-print",
                None,
                "想听后续",
                "楼主后面还有没有一起走完校园每一条路？番外。",
                (base + timedelta(minutes=9)).isoformat(),
                27,
            ),
            (
                "comment-service-print-5-reply-1",
                "post-service-print",
                "comment-service-print-5",
                "楼主",
                "还在慢慢走，等真的走完那天再来写一篇。",
                (base + timedelta(minutes=10)).isoformat(),
                16,
            ),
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
                "路过",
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
                "comment-service-print-6",
                "post-service-print",
                None,
                "路人",
                "替 Z 同学心动了一下，这种不夸张但一直记得细节的喜欢很难得。",
                (base + timedelta(minutes=19)).isoformat(),
                25,
            ),
            (
                "comment-service-print-7",
                "post-service-print",
                None,
                "北湖散步队",
                "最喜欢最后一句，不是遇见爱情，是遇见她。",
                (base + timedelta(minutes=20)).isoformat(),
                31,
            ),
            (
                "comment-service-print-8",
                "post-service-print",
                None,
                "认真读完了",
                "哭了 ",
                (base + timedelta(minutes=21)).isoformat(),
                22,
            ),
            (
                "comment-844f8f29f073403b",
                "post-service-print",
                None,
                "fzq",
                "我喜欢你",
                "2026-05-23T07:34:53.681237+00:00",
                0,
            ),
            (
                "comment-63d492cba9cd47d8",
                "post-library-seat",
                "comment-matchmaking-1",
                "wwl",
                "你还爱我吗",
                "2026-05-23T08:14:09.942697+00:00",
                0,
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
