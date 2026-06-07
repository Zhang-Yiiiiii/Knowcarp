from dataclasses import dataclass
from sqlite3 import Connection, IntegrityError, connect
from app.config import settings
MAX_VIEWS = 100

@dataclass(frozen=True)
class ViewItem:
    post_id: str; title: str; board: str; viewed_at: str

class ViewStore:
    def __init__(self):
        self._db_path = str(settings.app_sqlite_path)
        self._schema_ready = False

    def _ensure_schema(self):
        if self._schema_ready:
            return
        conn = connect(self._db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_view (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(user_id),
                post_id    TEXT NOT NULL REFERENCES posts(post_id),
                viewed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_view_uid_pid ON user_view(user_id, post_id)")
        conn.commit()
        conn.close()
        self._schema_ready = True

    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def record(self, uid, pid):
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    "UPDATE user_view SET viewed_at=datetime('now','localtime') WHERE user_id=? AND post_id=?",
                    (uid, pid)
                )
                if cur.rowcount == 0:
                    conn.execute("INSERT INTO user_view(user_id,post_id) VALUES(?,?)", (uid, pid))
                cnt = conn.execute("SELECT COUNT(*) FROM user_view WHERE user_id=?", (uid,)).fetchone()[0]
                if cnt > MAX_VIEWS:
                    conn.execute(
                        "DELETE FROM user_view WHERE id IN ("
                        "SELECT id FROM user_view WHERE user_id=? ORDER BY viewed_at ASC LIMIT ?"
                        ")", (uid, cnt - MAX_VIEWS)
                    )
                conn.commit()
            except IntegrityError:
                conn.rollback()  # post doesn't exist — silently skip

    def get_history(self, uid, limit=20):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT p.post_id,p.title,p.board,v.viewed_at "
                "FROM user_view v JOIN posts p ON p.post_id=v.post_id "
                "WHERE v.user_id=? AND p.status='published' "
                "ORDER BY v.viewed_at DESC LIMIT ?",
                (uid, limit)
            ).fetchall()
        return [ViewItem(*r) for r in rows]


# 模块级单例
view_store = ViewStore()
