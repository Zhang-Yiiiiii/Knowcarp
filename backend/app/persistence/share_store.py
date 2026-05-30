from dataclasses import dataclass
from sqlite3 import Connection, connect
from app.config import settings
from app.persistence.stats import incr_post_share

@dataclass(frozen=True)
class ShareItem:
    post_id: int; title: str; board: str; shared_at: str

class ShareStore:
    def __init__(self): self._db_path = str(settings.app_sqlite_path)
    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn
    def share(self, uid, pid):
        with self._connect() as conn:
            try: conn.execute("INSERT INTO user_share(user_id,post_id) VALUES(?,?)",(uid,pid)); incr_post_share(conn,pid); conn.commit()
            except: pass
    def get_shares(self, uid, page=1, page_size=20):
        off = (page-1)*page_size
        with self._connect() as conn:
            rows = conn.execute("SELECT p.post_id,p.title,p.board,s.created_at FROM user_share s JOIN posts p ON p.post_id=s.post_id WHERE s.user_id=? AND p.status='published' ORDER BY s.created_at DESC LIMIT ? OFFSET ?",(uid,page_size,off)).fetchall()
        return [ShareItem(*r) for r in rows]
