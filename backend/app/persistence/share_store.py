from dataclasses import dataclass
from sqlite3 import Connection, IntegrityError, connect
from app.config import settings
from app.persistence.stats import incr_post_share

@dataclass(frozen=True)
class ShareItem:
    post_id: str; title: str; board: str; shared_at: str

class ShareStore:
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
            CREATE TABLE IF NOT EXISTS user_share (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(user_id),
                post_id    TEXT NOT NULL REFERENCES posts(post_id),
                created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_share_uid_pid ON user_share(user_id, post_id)")
        conn.commit()
        conn.close()
        self._schema_ready = True

    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def share(self, uid, pid):
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("INSERT INTO user_share(user_id,post_id) VALUES(?,?)", (uid, pid))
                incr_post_share(conn, pid)
                conn.commit()
            except IntegrityError:
                conn.rollback()

    def get_shares(self, uid, page=1, page_size=20):
        off = (page-1) * page_size
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT p.post_id,p.title,p.board,s.created_at "
                "FROM user_share s JOIN posts p ON p.post_id=s.post_id "
                "WHERE s.user_id=? AND p.status='published' "
                "ORDER BY s.created_at DESC LIMIT ? OFFSET ?",
                (uid, page_size, off)
            ).fetchall()
        return [ShareItem(*r) for r in rows]


# 模块级单例
share_store = ShareStore()
