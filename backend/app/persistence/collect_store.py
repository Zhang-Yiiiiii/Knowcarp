from dataclasses import dataclass
from sqlite3 import Connection, IntegrityError, connect
from app.config import settings
from app.persistence.stats import incr_post_collect, decr_post_collect

@dataclass(frozen=True)
class CollectItem:
    post_id: str; title: str; board: str; author_user_id: int; collected_at: str

class CollectStore:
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
            CREATE TABLE IF NOT EXISTS user_collect (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(user_id),
                post_id    TEXT NOT NULL REFERENCES posts(post_id),
                created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_collect_uid_pid ON user_collect(user_id, post_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_collect_pid ON user_collect(post_id)")
        conn.commit()
        conn.close()
        self._schema_ready = True

    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def collect(self, uid, pid):
        """收藏帖子，返回 True=新插入，False=已存在/帖子不存在（幂等）。

        端点层根据返回值决定是否创建通知。
        """
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("INSERT INTO user_collect(user_id,post_id) VALUES(?,?)", (uid, pid))
                incr_post_collect(conn, pid)
                conn.commit()
                return True
            except IntegrityError:
                conn.rollback()
                return False

    def uncollect(self, uid, pid):
        self._ensure_schema()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("DELETE FROM user_collect WHERE user_id=? AND post_id=?", (uid, pid)).rowcount > 0:
                decr_post_collect(conn, pid)
            conn.commit()

    def is_collected(self, uid, pid):
        self._ensure_schema()
        with self._connect() as conn:
            return conn.execute("SELECT 1 FROM user_collect WHERE user_id=? AND post_id=?", (uid, pid)).fetchone() is not None

    def get_collections(self, uid, page=1, page_size=20):
        self._ensure_schema()
        off = (page-1) * page_size
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT p.post_id,p.title,p.board,p.user_id,c.created_at "
                "FROM user_collect c JOIN posts p ON p.post_id=c.post_id "
                "WHERE c.user_id=? AND p.status='published' "
                "ORDER BY c.created_at DESC LIMIT ? OFFSET ?",
                (uid, page_size, off)
            ).fetchall()
        return [CollectItem(*r) for r in rows]


# 模块级单例
collect_store = CollectStore()
