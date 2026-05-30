from dataclasses import dataclass
from sqlite3 import Connection, connect
from app.config import settings
from app.persistence.stats import incr_post_collect, decr_post_collect

@dataclass(frozen=True)
class CollectItem:
    post_id: int; title: str; board: str; author_user_id: int; collected_at: str

class CollectStore:
    def __init__(self): self._db_path = str(settings.app_sqlite_path)
    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn
    def collect(self, uid, pid):
        with self._connect() as conn:
            try: conn.execute("INSERT INTO user_collect(user_id,post_id) VALUES(?,?)",(uid,pid)); incr_post_collect(conn,pid); conn.commit()
            except: pass
    def uncollect(self, uid, pid):
        with self._connect() as conn:
            if conn.execute("DELETE FROM user_collect WHERE user_id=? AND post_id=?",(uid,pid)).rowcount > 0:
                decr_post_collect(conn,pid); conn.commit()
    def is_collected(self, uid, pid):
        with self._connect() as conn:
            return conn.execute("SELECT 1 FROM user_collect WHERE user_id=? AND post_id=?",(uid,pid)).fetchone() is not None
    def get_collections(self, uid, page=1, page_size=20):
        off = (page-1)*page_size
        with self._connect() as conn:
            rows = conn.execute("SELECT p.post_id,p.title,p.board,p.user_id,c.created_at FROM user_collect c JOIN posts p ON p.post_id=c.post_id WHERE c.user_id=? AND p.status='published' ORDER BY c.created_at DESC LIMIT ? OFFSET ?", (uid,page_size,off)).fetchall()
        return [CollectItem(*r) for r in rows]
