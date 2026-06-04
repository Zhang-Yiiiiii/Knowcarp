"""用户关注/取关持久层：建表自愈、关注、取关、粉丝/关注列表。"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from sqlite3 import Connection, IntegrityError, connect
from typing import Optional

from app.config import settings
from app.persistence.stats import incr_follow_counts, decr_follow_counts


@dataclass(frozen=True)
class FollowItem:
    """关注/粉丝列表中的单个用户记录。"""
    user_id: int
    username: str
    nickname: str
    avatar: str
    created_at: str


class FollowStore:
    """关注关系的持久层封装。

    支持两种连接模式：
    - 外部传入 conn（用于测试事务隔离）
    - 内部自管 conn（生产模式，每次操作自己打开/关闭连接）
    """

    def __init__(self, conn: Connection | None = None) -> None:
        self._conn = conn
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
            CREATE TABLE IF NOT EXISTS user_follow (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id        INTEGER NOT NULL REFERENCES users(user_id),
                follow_user_id INTEGER NOT NULL REFERENCES users(user_id),
                created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                UNIQUE(user_id, follow_user_id)
            );

            CREATE INDEX IF NOT EXISTS idx_follow_uid
                ON user_follow(user_id);

            CREATE INDEX IF NOT EXISTS idx_follow_fuid
                ON user_follow(follow_user_id);
            """
        )
        conn.commit()
        conn.close()
        self._schema_ready = True

    @contextmanager
    def _get_conn(self):
        """获取连接上下文管理器。

        外部 conn 模式（self._conn 不为 None）：直接 yield，不管理生命周期。
        内部模式：创建新连接，finally 中自动关闭。
        """
        if self._conn is not None:
            yield self._conn
        else:
            conn = connect(self._db_path)
            conn.row_factory = lambda _cursor, row: row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            try:
                yield conn
            finally:
                conn.close()

    def follow(self, user_id: int, follow_user_id: int) -> None:
        """关注用户。已关注时静默忽略（幂等）。"""
        if user_id == follow_user_id:
            raise ValueError("Cannot follow yourself")
        self._ensure_schema()
        with self._get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "INSERT INTO user_follow (user_id, follow_user_id) VALUES (?, ?)",
                    (user_id, follow_user_id),
                )
                incr_follow_counts(conn, user_id, follow_user_id)
                conn.commit()
            except IntegrityError:
                conn.rollback()  # 已关注，静默忽略

    def unfollow(self, user_id: int, follow_user_id: int) -> None:
        """取消关注用户（幂等）。"""
        self._ensure_schema()
        with self._get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "DELETE FROM user_follow WHERE user_id = ? AND follow_user_id = ?",
                (user_id, follow_user_id),
            )
            if cur.rowcount > 0:
                decr_follow_counts(conn, user_id, follow_user_id)
            conn.commit()

    def is_following(self, user_id: int, follow_user_id: int) -> bool:
        """检查是否已关注。"""
        self._ensure_schema()
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM user_follow WHERE user_id = ? AND follow_user_id = ?",
                (user_id, follow_user_id),
            ).fetchone()
        return row is not None

    def get_following(self, user_id: int, page: int = 1, page_size: int = 20) -> list[FollowItem]:
        """分页获取关注列表（仅返回活跃用户）。"""
        self._ensure_schema()
        offset = (page - 1) * page_size
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT u.user_id, u.username, p.nickname, p.avatar, f.created_at
                   FROM user_follow f
                   JOIN users u ON u.user_id = f.follow_user_id
                   JOIN user_profile p ON p.user_id = f.follow_user_id
                   WHERE f.user_id = ? AND u.status = 'active'
                   ORDER BY f.created_at DESC LIMIT ? OFFSET ?""",
                (user_id, page_size, offset),
            ).fetchall()
        return [FollowItem(r[0], r[1], r[2] or "", r[3] or "", r[4]) for r in rows]

    def get_followers(self, user_id: int, page: int = 1, page_size: int = 20) -> list[FollowItem]:
        """分页获取粉丝列表（仅返回活跃用户）。"""
        self._ensure_schema()
        offset = (page - 1) * page_size
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT u.user_id, u.username, p.nickname, p.avatar, f.created_at
                   FROM user_follow f
                   JOIN users u ON u.user_id = f.user_id
                   JOIN user_profile p ON p.user_id = f.user_id
                   WHERE f.follow_user_id = ? AND u.status = 'active'
                   ORDER BY f.created_at DESC LIMIT ? OFFSET ?""",
                (user_id, page_size, offset),
            ).fetchall()
        return [FollowItem(r[0], r[1], r[2] or "", r[3] or "", r[4]) for r in rows]

    def following_count(self, user_id: int) -> int:
        """关注数。"""
        self._ensure_schema()
        with self._get_conn() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM user_follow WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
        return count

    def follower_count(self, user_id: int) -> int:
        """粉丝数。"""
        self._ensure_schema()
        with self._get_conn() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM user_follow WHERE follow_user_id = ?", (user_id,)
            ).fetchone()[0]
        return count


# 模块级单例
follow_store = FollowStore()
