"""通知持久层：建表自愈、创建通知、查询列表、已读标记。

通知在互动发生时由 API 端点层创建（store 层只负责原子 CRUD）。
去重规则：同一 sender 对同一 post 的同类型通知，24h 内只更新时间戳。
评论通知例外：每条评论/回复生成独立通知，不去重。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from sqlite3 import Connection, IntegrityError, connect

from app.config import settings


@dataclass(frozen=True)
class NotificationRow:
    """内存中的一条通知记录。"""

    id: int
    recipient_user_id: int
    sender_user_id: int
    type: str  # 'like' | 'collect' | 'comment' | 'system'
    post_id: str | None
    comment_id: str | None
    title: str
    content: str
    is_read: bool
    created_at: str


class NotificationStore:
    """通知表的持久层封装。"""

    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)
        self._schema_ready = False

    def _ensure_schema(self) -> None:
        """自愈建表 + 索引，幂等。"""
        if self._schema_ready:
            return
        conn = connect(self._db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_user_id INTEGER NOT NULL,
                sender_user_id    INTEGER NOT NULL,
                type              TEXT NOT NULL CHECK(type IN ('like','collect','comment','system')),
                post_id           TEXT,
                comment_id        TEXT,
                title             TEXT NOT NULL,
                content           TEXT NOT NULL,
                is_read           INTEGER NOT NULL DEFAULT 0,
                created_at        TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_notif_recipient
                ON notifications(recipient_user_id, created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_notif_recipient_unread
                ON notifications(recipient_user_id, is_read);
            """
        )
        conn.commit()
        conn.close()
        self._schema_ready = True

    def _connect(self) -> Connection:
        """创建带 WAL + foreign_keys 的 SQLite 连接，保留默认 Row 行为。"""
        from sqlite3 import Row
        c = connect(self._db_path)
        c.row_factory = Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        return c

    # ---- 公开 API ----

    def create(
        self,
        *,
        recipient_user_id: int,
        sender_user_id: int,
        type: str,
        post_id: str | None = None,
        comment_id: str | None = None,
        title: str,
        content: str,
    ) -> int | None:
        """创建一条通知，返回通知 ID。

        同 sender+post+type 的 like/collect 通知 24h 内去重（仅更新 created_at，
        不重置 is_read，避免已读通知复现）。
        comment 类型不去重（每条评论独立通知）。
        去重检查和 INSERT 在同一连接内完成，避免 TOCTOU 竞态。
        所有时间统一使用 UTC。
        """

        self._ensure_schema()
        # 统一使用 UTC 时间戳
        now = datetime.now(UTC).isoformat()

        with self._connect() as conn:
            # 非评论类型：检查 24h 内是否有同一 sender+post+type 的通知
            if type != "comment" and post_id:
                existing = conn.execute(
                    """
                    SELECT id FROM notifications
                    WHERE recipient_user_id = ?
                      AND sender_user_id = ?
                      AND type = ?
                      AND post_id = ?
                      AND created_at > datetime('now', '-24 hours')
                    LIMIT 1
                    """,
                    (recipient_user_id, sender_user_id, type, post_id),
                ).fetchone()
                if existing is not None:
                    # 仅更新 created_at，不重置 is_read
                    conn.execute(
                        "UPDATE notifications SET created_at = ? WHERE id = ?",
                        (now, existing[0]),
                    )
                    conn.commit()
                    return existing[0]

            # 新建通知
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO notifications (
                        recipient_user_id, sender_user_id, type,
                        post_id, comment_id, title, content, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        recipient_user_id,
                        sender_user_id,
                        type,
                        post_id,
                        comment_id,
                        title,
                        content,
                        now,
                    ),
                )
                conn.commit()
                return cursor.lastrowid
            except IntegrityError:
                return None

    def get_notifications(
        self,
        user_id: int,
        *,
        type_filter: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> list[NotificationRow]:
        """分页获取用户通知列表，可按类型过滤。"""
        self._ensure_schema()
        offset = (page - 1) * page_size
        with self._connect() as conn:
            if type_filter and type_filter != "all":
                rows = conn.execute(
                    """
                    SELECT id, recipient_user_id, sender_user_id, type,
                           post_id, comment_id, title, content, is_read, created_at
                    FROM notifications
                    WHERE recipient_user_id = ? AND type = ?
                    ORDER BY created_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    (user_id, type_filter, page_size, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, recipient_user_id, sender_user_id, type,
                           post_id, comment_id, title, content, is_read, created_at
                    FROM notifications
                    WHERE recipient_user_id = ?
                    ORDER BY created_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    (user_id, page_size, offset),
                ).fetchall()
        return [self._row_to_notification(r) for r in rows]

    def get_unread_count(self, user_id: int) -> int:
        """获取用户未读通知数量。"""
        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM notifications
                WHERE recipient_user_id = ? AND is_read = 0
                """,
                (user_id,),
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def mark_read(self, notification_id: int, user_id: int) -> bool:
        """标记单条通知已读，返回是否实际更新（False=不存在或无权）。"""
        self._ensure_schema()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE notifications SET is_read = 1
                WHERE id = ? AND recipient_user_id = ? AND is_read = 0
                """,
                (notification_id, user_id),
            )
            conn.commit()
            return cursor.rowcount > 0

    def mark_all_read(self, user_id: int, *, type_filter: str | None = None) -> int:
        """标记所有通知已读，可选按类型过滤，返回更新的条数。"""
        self._ensure_schema()
        with self._connect() as conn:
            if type_filter:
                cursor = conn.execute(
                    """
                    UPDATE notifications SET is_read = 1
                    WHERE recipient_user_id = ? AND is_read = 0 AND type = ?
                    """,
                    (user_id, type_filter),
                )
            else:
                cursor = conn.execute(
                    """
                    UPDATE notifications SET is_read = 1
                    WHERE recipient_user_id = ? AND is_read = 0
                    """,
                    (user_id,),
                )
            conn.commit()
            return cursor.rowcount

    # ---- 内部 ----

    def _row_to_notification(self, row) -> NotificationRow:
        """将数据库行转换为 NotificationRow。"""
        return NotificationRow(
            id=int(row["id"]),
            recipient_user_id=int(row["recipient_user_id"]),
            sender_user_id=int(row["sender_user_id"]),
            type=str(row["type"]),
            post_id=str(row["post_id"]) if row["post_id"] is not None else None,
            comment_id=str(row["comment_id"]) if row["comment_id"] is not None else None,
            title=str(row["title"]),
            content=str(row["content"]),
            is_read=bool(row["is_read"]),
            created_at=str(row["created_at"]),
        )


# 模块级单例
notification_store = NotificationStore()
