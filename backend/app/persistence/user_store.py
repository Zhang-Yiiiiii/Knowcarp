"""SQLite-backed persistence for user accounts.

Follows the same patterns as knowledge_store.py:
  - _ensure_schema() for auto-creating the users table
  - Dataclass row wrapper (UserRow)
  - Class-based store with a module-level singleton

Refs:
  - calchiwo/auth-system-from-scratch: SQLite CRUD for users
  - minsh30/Auth-RBAC-API: user model fields (id, username, hashed_password, role, is_active, created_at)
  - Project own knowledge_store.py: class + _ensure_schema() + dataclass pattern
"""

from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Connection, connect

from app.auth.password import hash_password
from app.config import settings


@dataclass(frozen=True)
class UserRow:
    """In-memory representation of one user row."""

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


class UserStore:
    """Persist user accounts in the application SQLite database."""

    def __init__(self) -> None:
        self._db_path = str(settings.app_sqlite_path)
        self._schema_ready = False

    def _connect(self) -> Connection:
        conn = connect(self._db_path)
        conn.row_factory = lambda _cursor, row: row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    username     TEXT    NOT NULL UNIQUE,
                    password     TEXT    NOT NULL,
                    display_name TEXT    NOT NULL DEFAULT '',
                    email        TEXT    DEFAULT '',
                    avatar       TEXT    DEFAULT '',
                    role         TEXT    NOT NULL DEFAULT 'user'
                                 CHECK(role IN ('user', 'admin')),
                    bio          TEXT    DEFAULT '',
                    status       TEXT    NOT NULL DEFAULT 'active'
                                 CHECK(status IN ('active', 'disabled')),
                    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
                    updated_at   TEXT    NOT NULL DEFAULT (datetime('now'))
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username
                    ON users(username);
            """)
        self._schema_ready = True

    @staticmethod
    def _row_to_user(row: tuple) -> UserRow:
        return UserRow(
            id=row[0],
            username=row[1],
            password=row[2],
            display_name=row[3] or "",
            email=row[4] or "",
            avatar=row[5] or "",
            role=row[6],
            bio=row[7] or "",
            status=row[8],
            created_at=row[9],
            updated_at=row[10],
        )

    # ---- CRUD ----

    def create(
        self,
        username: str,
        password: str,
        display_name: str = "",
        email: str = "",
        role: str = "user",
    ) -> UserRow:
        hashed = hash_password(password)
        self._ensure_schema()
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO users (username, password, display_name, email, role)
                   VALUES (?, ?, ?, ?, ?)""",
                (username, hashed, display_name, email, role),
            )
            conn.commit()
            return self.get_by_id(cur.lastrowid)

    def get_by_id(self, user_id: int) -> UserRow | None:
        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        return self._row_to_user(row) if row else None

    def get_by_username(self, username: str) -> UserRow | None:
        self._ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
        return self._row_to_user(row) if row else None

    def update(self, user_id: int, **kwargs: object) -> bool:
        """Update user fields by keyword. Only allowed columns are accepted.

        Allowed keys: display_name, email, avatar, bio, role, status, password.
        Returns True if at least one column was updated.
        """
        allowed = {"display_name", "email", "avatar", "bio", "role", "status"}
        updates: dict[str, object] = {}
        for k, v in kwargs.items():
            if k in allowed and v is not None:
                updates[k] = v
        # password needs hashing and is handled separately
        if "password" in kwargs and kwargs["password"] is not None:
            updates["password"] = hash_password(str(kwargs["password"]))
        if not updates:
            return False
        # updated_at must be set via the SQL function inline — binding the
        # string "datetime('now')" as a parameter stores the literal text.
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        set_clause += ", updated_at = datetime('now')"
        values = list(updates.values()) + [user_id]
        self._ensure_schema()
        with self._connect() as conn:
            cur = conn.execute(
                f"UPDATE users SET {set_clause} WHERE id = ?", values
            )
            conn.commit()
            return cur.rowcount > 0

    def list(
        self,
        page: int = 1,
        page_size: int = 20,
        search: str = "",
        status: str = "",
        role: str = "",
    ) -> tuple[list[UserRow], int]:
        """Paginated user list with optional search and status filter."""
        conditions: list[str] = []
        params: list[object] = []
        if search:
            conditions.append("(username LIKE ? OR display_name LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        if status:
            conditions.append("status = ?")
            params.append(status)
        if role:
            conditions.append("role = ?")
            params.append(role)
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        offset = (page - 1) * page_size
        self._ensure_schema()
        with self._connect() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) FROM users{where}", params
            ).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM users{where} ORDER BY created_at DESC "
                f"LIMIT ? OFFSET ?",
                tuple(params) + (page_size, offset),
            ).fetchall()
        return [self._row_to_user(r) for r in rows], total

    def delete(self, user_id: int) -> bool:
        """Soft-delete: set status to 'disabled'."""
        return self.update(user_id, status="disabled")

    # ---- admin bootstrap ----

    def ensure_admin(self) -> None:
        """Create or sync the admin account from .env settings.

        Called during app startup (lifespan). If the configured admin
        account already exists its password is updated to match .env;
        otherwise a fresh admin user is created.
        """
        admin_user = settings.admin_username
        admin_pass = settings.admin_password
        if not admin_pass:
            return

        existing = self.get_by_username(admin_user)
        if existing:
            if existing.role != "admin" or existing.status != "active":
                self.update(existing.id, role="admin", status="active")
            hashed = hash_password(admin_pass)
            self._ensure_schema()
            with self._connect() as conn:
                conn.execute(
                    "UPDATE users SET password = ?, updated_at = datetime('now') "
                    "WHERE id = ?",
                    (hashed, existing.id),
                )
                conn.commit()
        else:
            self.create(admin_user, admin_pass, display_name="管理员", role="admin")


# Module-level singleton — mirrors the pattern in knowledge_store.py
user_store = UserStore()
