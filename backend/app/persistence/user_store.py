"""SQLite-backed persistence for user accounts.

Schema: users (login fields) + user_profile (display/stats).
Public API unchanged — callers continue to use UserRow with the same fields.
"""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, IntegrityError, connect
from typing import Optional

from app.auth.password import hash_password
from app.config import settings


@dataclass(frozen=True)
class UserRow:
    """In-memory representation of one user row (compatible with v1 callers)."""

    id: int
    username: str
    password: str
    display_name: str
    email: str
    avatar: str
    role: str
    bio: str
    status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ProfileRow:
    """In-memory representation of one user_profile row."""

    user_id: int
    nickname: str
    avatar: str
    bio: str
    like_num: int
    collect_num: int
    post_count: int
    follow_count: int
    fan_count: int
    updated_at: str


class UserStore:
    """Persist user accounts in the application SQLite database."""

    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)
        self._schema_ready = False

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                    username    TEXT NOT NULL UNIQUE,
                    password    TEXT NOT NULL,
                    role        TEXT NOT NULL CHECK(role IN ('user','admin')) DEFAULT 'user',
                    status      TEXT NOT NULL CHECK(status IN ('active','disabled')) DEFAULT 'active',
                    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    last_login_at TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username);

                CREATE TABLE IF NOT EXISTS user_profile (
                    user_id       INTEGER PRIMARY KEY REFERENCES users(user_id),
                    nickname      TEXT NOT NULL DEFAULT '',
                    avatar        TEXT DEFAULT '',
                    bio           TEXT DEFAULT '',
                    like_num      INTEGER NOT NULL DEFAULT 0,
                    collect_num   INTEGER NOT NULL DEFAULT 0,
                    post_count    INTEGER NOT NULL DEFAULT 0,
                    follow_count  INTEGER NOT NULL DEFAULT 0,
                    fan_count     INTEGER NOT NULL DEFAULT 0,
                    updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
                );
            """)
            # 自愈迁移：适配旧 users 表的 id 列名
            cols = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
            if "id" in cols and "user_id" not in cols:
                conn.execute("ALTER TABLE users RENAME COLUMN id TO user_id")
            if "last_login_at" not in cols:
                conn.execute("ALTER TABLE users ADD COLUMN last_login_at TEXT")
        self._schema_ready = True

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @staticmethod
    def _row_to_user(row: tuple) -> UserRow:
        # row comes from JOIN: users.* + user_profile.(nickname, avatar, bio)
        # users: user_id, username, password, role, status, created_at, updated_at, last_login_at
        # user_profile: nickname, avatar, bio
        return UserRow(
            id=row[0],          # users.user_id
            username=row[1],    # users.username
            password=row[2],    # users.password
            display_name=row[8] or "",   # user_profile.nickname
            email="",           # deprecated, no longer stored
            avatar=row[9] or "",  # user_profile.avatar
            role=row[3],        # users.role
            bio=row[10] or "",   # user_profile.bio
            status=row[4],      # users.status
            created_at=row[5],  # users.created_at
            updated_at=row[6],  # users.updated_at
        )

    @staticmethod
    def _row_to_profile(row: tuple) -> ProfileRow:
        return ProfileRow(*row)

    # ---- users CRUD ----

    def create(
        self,
        username: str,
        password: str,
        display_name: str = "",
        email: str = "",
        role: str = "user",
    ) -> UserRow:
        """原子创建用户：users + user_profile 在同一事务内完成。"""
        self._ensure_schema()
        hashed = hash_password(password)
        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute(
                    "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                    (username, hashed, role),
                )
                user_id = cur.lastrowid
                conn.execute(
                    "INSERT INTO user_profile (user_id, nickname) VALUES (?, ?)",
                    (user_id, display_name or username),
                )
                conn.commit()
            except IntegrityError:
                conn.rollback()
                raise ValueError(f"Username '{username}' already exists")
            return self._get_by_id(conn, user_id)

    def get_by_id(self, user_id: int) -> UserRow | None:
        self._ensure_schema()
        with self._connect() as conn:
            return self._get_by_id(conn, user_id)

    def _get_by_id(self, conn: Connection, user_id: int) -> UserRow | None:
        row = conn.execute(
            """SELECT u.user_id, u.username, u.password, u.role, u.status,
                      u.created_at, u.updated_at, u.last_login_at,
                      p.nickname, p.avatar, p.bio
               FROM users u
               LEFT JOIN user_profile p ON p.user_id = u.user_id
               WHERE u.user_id = ?""",
            (user_id,),
        ).fetchone()
        return self._row_to_user(row) if row else None

    def get_by_username(self, username: str) -> UserRow | None:
        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                """SELECT u.user_id, u.username, u.password, u.role, u.status,
                          u.created_at, u.updated_at, u.last_login_at,
                          p.nickname, p.avatar, p.bio
                   FROM users u
                   LEFT JOIN user_profile p ON p.user_id = u.user_id
                   WHERE u.username = ?""",
                (username,),
            ).fetchone()
            return self._row_to_user(row) if row else None

    def update(self, user_id: int, **kwargs: object) -> bool:
        """原子更新用户字段。Allowed: display_name, email, avatar, bio, role, status, password。

        email 字段已废弃，传入后会记录日志但不会持久化。
        """
        import logging
        _logger = logging.getLogger(__name__)

        self._ensure_schema()
        allowed_user = {"role", "status"}
        allowed_profile = {"display_name", "email", "avatar", "bio"}
        user_updates: dict[str, object] = {}
        profile_updates: dict[str, object] = {}

        for k, v in kwargs.items():
            if v is None:
                continue
            if k in allowed_user:
                user_updates[k] = v
            elif k in allowed_profile:
                # map legacy field names to profile columns
                if k == "display_name":
                    profile_updates["nickname"] = v
                elif k == "email":
                    _logger.warning("email field is deprecated and will be ignored for user_id=%s", user_id)
                    continue
                elif k == "avatar":
                    profile_updates["avatar"] = v
                elif k == "bio":
                    profile_updates["bio"] = v

        if "password" in kwargs and kwargs["password"] is not None:
            user_updates["password"] = hash_password(str(kwargs["password"]))

        if not user_updates and not profile_updates:
            return False

        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                affected = 0
                if user_updates:
                    set_u = ", ".join(f"{k} = ?" for k in user_updates)
                    vals_u = list(user_updates.values()) + [user_id]
                    cur = conn.execute(
                        f"UPDATE users SET {set_u}, updated_at = datetime('now','localtime') WHERE user_id = ?",
                        vals_u,
                    )
                    affected += cur.rowcount
                if profile_updates:
                    set_p = ", ".join(f"{k} = ?" for k in profile_updates)
                    vals_p = list(profile_updates.values()) + [user_id]
                    cur = conn.execute(
                        f"UPDATE user_profile SET {set_p}, updated_at = datetime('now','localtime') WHERE user_id = ?",
                        vals_p,
                    )
                    affected += cur.rowcount
                conn.commit()
                return affected > 0
            except Exception:
                conn.rollback()
                raise

    def list(
        self,
        page: int = 1,
        page_size: int = 20,
        search: str = "",
        status: str = "",
        role: str = "",
    ) -> tuple[list[UserRow], int]:
        self._ensure_schema()
        conditions: list[str] = []
        params: list[object] = []
        if search:
            conditions.append(
                "(u.username LIKE ? OR p.nickname LIKE ?)"
            )
            params.extend([f"%{search}%", f"%{search}%"])
        if status:
            conditions.append("u.status = ?")
            params.append(status)
        if role:
            conditions.append("u.role = ?")
            params.append(role)
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        offset = (page - 1) * page_size

        with self._connect() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) FROM users u LEFT JOIN user_profile p ON p.user_id = u.user_id{where}",
                params,
            ).fetchone()[0]
            rows = conn.execute(
                f"""SELECT u.user_id, u.username, u.password, u.role, u.status,
                           u.created_at, u.updated_at, u.last_login_at,
                           p.nickname, p.avatar, p.bio
                    FROM users u
                    LEFT JOIN user_profile p ON p.user_id = u.user_id
                    {where}
                    ORDER BY u.created_at DESC LIMIT ? OFFSET ?""",
                tuple(params) + (page_size, offset),
            ).fetchall()
        return [self._row_to_user(r) for r in rows], total

    def delete(self, user_id: int) -> bool:
        return self.update(user_id, status="disabled")

    def record_login(self, user_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET last_login_at = datetime('now','localtime') WHERE user_id = ?",
                (user_id,),
            )
            conn.commit()

    # ---- user_profile CRUD ----

    def get_profile(self, user_id: int) -> ProfileRow | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id, nickname, avatar, bio, like_num, collect_num, post_count, follow_count, fan_count, updated_at FROM user_profile WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return self._row_to_profile(row) if row else None

    def update_profile(self, user_id: int, **kwargs) -> bool:
        allowed = {"nickname", "avatar", "bio"}
        updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
        if not updates:
            return False
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [user_id]
        with self._connect() as conn:
            cur = conn.execute(
                f"UPDATE user_profile SET {set_clause}, updated_at = datetime('now','localtime') WHERE user_id = ?",
                values,
            )
            conn.commit()
            return cur.rowcount > 0

    # ---- admin bootstrap ----

    def ensure_admin(self) -> None:
        admin_user = settings.admin_username
        admin_pass = settings.admin_password
        if not admin_pass:
            return

        existing = self.get_by_username(admin_user)
        if existing:
            if existing.role != "admin" or existing.status != "active":
                self.update(existing.id, role="admin", status="active")
            hashed = hash_password(admin_pass)
            with self._connect() as conn:
                conn.execute(
                    "UPDATE users SET password = ?, updated_at = datetime('now','localtime') WHERE user_id = ?",
                    (hashed, existing.id),
                )
                conn.commit()
        else:
            self.create(admin_user, admin_pass, display_name="管理员", role="admin")


# Module-level singleton
user_store = UserStore()
