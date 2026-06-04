"""SQLite-backed persistence for post LLM-review records.

一张 ``post_reviews`` 表一表两用：
- 候选筛选用的状态：每帖最新一条审核（评论数指纹）、该帖是否已被审核入库；
- 后台可见的审核轨迹：每次 LLM 判定 append 一行，含判定理由与生成的草稿。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from sqlite3 import Connection, Row, connect
from uuid import uuid4

from app.config import Settings, settings


@dataclass(frozen=True)
class PostReviewRecord:
    """One LLM review verdict for a post.

    `reviewed_comment_ids` / `supporting_comment_ids` / `ignored_comment_ids` 用稳定的
    comment_id（不是 index）记录本轮 LLM 实际审了哪些评论、采纳/忽略了哪些。下一轮重审
    时根据这些 id 集合算出「未审评论」，只把未审评论喂进 LLM、不重复消耗已审过的评论。
    """

    id: str
    post_id: str
    reviewed_at: datetime
    comment_count: int
    verdict: str  # "valuable" | "not_valuable"
    reason: str
    draft_title: str | None
    draft_content: str | None
    draft_board: str | None
    knowledge_entry_id: str | None
    ingested: bool
    reviewed_comment_ids: list[str] = field(default_factory=list)
    supporting_comment_ids: list[str] = field(default_factory=list)
    ignored_comment_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ReviewLogResult:
    """Result of a paginated review-log query."""

    items: list[PostReviewRecord]
    total: int


class PostReviewStore:
    """Persist post LLM-review verdicts in the application SQLite database."""

    def __init__(self, config: Settings = settings) -> None:
        self._config = config
        self._schema_ready = False

    def record(
        self,
        *,
        post_id: str,
        comment_count: int,
        verdict: str,
        reason: str,
        draft_title: str | None = None,
        draft_content: str | None = None,
        draft_board: str | None = None,
        knowledge_entry_id: str | None = None,
        reviewed_comment_ids: list[str] | None = None,
        supporting_comment_ids: list[str] | None = None,
        ignored_comment_ids: list[str] | None = None,
    ) -> PostReviewRecord:
        review_id = uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO post_reviews (
                    id, post_id, reviewed_at, comment_count, verdict, reason,
                    draft_title, draft_content, draft_board, knowledge_entry_id, ingested,
                    reviewed_comment_ids, supporting_comment_ids, ignored_comment_ids
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)""",
                (
                    review_id,
                    post_id,
                    now,
                    int(comment_count),
                    verdict,
                    reason,
                    draft_title,
                    draft_content,
                    draft_board,
                    knowledge_entry_id,
                    json.dumps(reviewed_comment_ids or [], ensure_ascii=False),
                    json.dumps(supporting_comment_ids or [], ensure_ascii=False),
                    json.dumps(ignored_comment_ids or [], ensure_ascii=False),
                ),
            )
        return self._require(review_id)

    def list_by_post(self, post_id: str) -> list[PostReviewRecord]:
        """该帖子的全部审核记录（旧→新），供算「未审评论集合」用。"""

        self._ensure_schema()
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM post_reviews WHERE post_id = ?
                   ORDER BY reviewed_at ASC, rowid ASC""",
                (post_id,),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def get_latest(self, post_id: str) -> PostReviewRecord | None:
        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM post_reviews WHERE post_id = ?
                   ORDER BY reviewed_at DESC, rowid DESC LIMIT 1""",
                (post_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def list_logs(self, *, page: int = 1, page_size: int = 20) -> ReviewLogResult:
        self._ensure_schema()
        with self._connect() as conn:
            total = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM post_reviews").fetchone()["cnt"]
            )
            offset = (max(1, page) - 1) * page_size
            rows = conn.execute(
                """SELECT * FROM post_reviews
                   ORDER BY reviewed_at DESC, rowid DESC LIMIT ? OFFSET ?""",
                (page_size, offset),
            ).fetchall()
        return ReviewLogResult(
            items=[self._row_to_record(row) for row in rows],
            total=total,
        )

    def has_ingested_post(self, post_id: str) -> bool:
        """Whether any review of this post has already been ingested (终态)."""

        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM post_reviews WHERE post_id = ? AND ingested = 1 LIMIT 1",
                (post_id,),
            ).fetchone()
        return row is not None

    def which_posts_ingested(self, post_ids: list[str]) -> set[str]:
        """批量查：给定 post_id 列表里，哪些已经被审核入库（用于 feed 卡片打标）。"""

        if not post_ids:
            return set()
        self._ensure_schema()
        placeholders = ",".join("?" * len(post_ids))
        with self._connect() as conn:
            rows = conn.execute(
                f"""SELECT DISTINCT post_id FROM post_reviews
                    WHERE ingested = 1 AND post_id IN ({placeholders})""",
                tuple(post_ids),
            ).fetchall()
        return {str(row["post_id"]) for row in rows}

    def mark_ingested(self, knowledge_entry_id: str) -> bool:
        """Flag the review tied to an approved knowledge entry as ingested."""

        self._ensure_schema()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE post_reviews SET ingested = 1 WHERE knowledge_entry_id = ?",
                (knowledge_entry_id,),
            )
        return cursor.rowcount > 0

    def unmark_ingested_by_entry(self, knowledge_entry_id: str) -> int:
        """删 entry 时联动把对应 review 的 ingested 翻回 0，让帖子可被重新捞回审核。

        Returns:
            受影响的 review 行数。
        """

        self._ensure_schema()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE post_reviews SET ingested = 0 WHERE knowledge_entry_id = ?",
                (knowledge_entry_id,),
            )
        return int(cursor.rowcount or 0)

    def latest_by_entry(self, knowledge_entry_id: str) -> PostReviewRecord | None:
        """按 knowledge_entry_id 取最近一条审核记录，供 admin approve UI 按需拉
        supporting_comment_ids（避开「池子只装 50 条」的覆盖率问题）。"""

        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM post_reviews WHERE knowledge_entry_id = ?
                   ORDER BY reviewed_at DESC, rowid DESC LIMIT 1""",
                (knowledge_entry_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    # ---- schema ----

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS post_reviews (
                    id                  TEXT PRIMARY KEY,
                    post_id             TEXT NOT NULL,
                    reviewed_at         TEXT NOT NULL,
                    comment_count       INTEGER NOT NULL DEFAULT 0,
                    verdict             TEXT NOT NULL,
                    reason              TEXT NOT NULL DEFAULT '',
                    draft_title         TEXT,
                    draft_content       TEXT,
                    draft_board         TEXT,
                    knowledge_entry_id  TEXT,
                    ingested            INTEGER NOT NULL DEFAULT 0,
                    reviewed_comment_ids   TEXT NOT NULL DEFAULT '[]',
                    supporting_comment_ids TEXT NOT NULL DEFAULT '[]',
                    ignored_comment_ids    TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS idx_post_reviews_post
                    ON post_reviews(post_id);
                CREATE INDEX IF NOT EXISTS idx_post_reviews_reviewed_at
                    ON post_reviews(reviewed_at DESC);
                CREATE INDEX IF NOT EXISTS idx_post_reviews_entry
                    ON post_reviews(knowledge_entry_id);
                """)
            # 向后兼容：旧库已有 post_reviews 表但缺这三列时，逐列补加（SQLite 不支持
            # CREATE TABLE IF NOT EXISTS 时新增列；ALTER TABLE 无 IF NOT EXISTS）。
            existing = {row["name"] for row in conn.execute("PRAGMA table_info(post_reviews)")}
            for col in (
                "reviewed_comment_ids",
                "supporting_comment_ids",
                "ignored_comment_ids",
            ):
                if col not in existing:
                    conn.execute(
                        f"ALTER TABLE post_reviews ADD COLUMN {col} TEXT NOT NULL DEFAULT '[]'"
                    )
        self._schema_ready = True

    def _connect(self) -> Connection:
        db_path = self._config.app_sqlite_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = connect(db_path)
        connection.row_factory = Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _require(self, review_id: str) -> PostReviewRecord:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM post_reviews WHERE id = ?", (review_id,)
            ).fetchone()
        return self._row_to_record(row)

    @staticmethod
    def _row_to_record(row: Row) -> PostReviewRecord:
        def _load_ids(value: object) -> list[str]:
            if not value:
                return []
            try:
                parsed = json.loads(str(value))
            except (json.JSONDecodeError, TypeError):
                return []
            if not isinstance(parsed, list):
                return []
            return [str(item) for item in parsed]

        return PostReviewRecord(
            id=str(row["id"]),
            post_id=str(row["post_id"]),
            reviewed_at=datetime.fromisoformat(row["reviewed_at"]),
            comment_count=int(row["comment_count"]),
            verdict=str(row["verdict"]),
            reason=str(row["reason"]),
            draft_title=row["draft_title"],
            draft_content=row["draft_content"],
            draft_board=row["draft_board"],
            knowledge_entry_id=row["knowledge_entry_id"],
            ingested=bool(row["ingested"]),
            reviewed_comment_ids=_load_ids(row["reviewed_comment_ids"]),
            supporting_comment_ids=_load_ids(row["supporting_comment_ids"]),
            ignored_comment_ids=_load_ids(row["ignored_comment_ids"]),
        )


post_review_store = PostReviewStore()
