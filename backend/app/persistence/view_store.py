from dataclasses import dataclass
from sqlite3 import Connection, connect
from app.config import settings
MAX_VIEWS = 100

@dataclass(frozen=True)
class ViewItem:
    post_id: int; title: str; board: str; viewed_at: str

class ViewStore:
    def __init__(self): self._db_path = str(settings.app_sqlite_path)
    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn
    def record(self, uid, pid):
        with self._connect() as conn:
            cur = conn.execute("UPDATE user_view SET viewed_at=datetime('now','localtime') WHERE user_id=? AND post_id=?",(uid,pid))
            if cur.rowcount == 0: conn.execute("INSERT INTO user_view(user_id,post_id) VALUES(?,?)",(uid,pid))
            cnt = conn.execute("SELECT COUNT(*) FROM user_view WHERE user_id=?",(uid,)).fetchone()[0]
            if cnt > MAX_VIEWS: conn.execute("DELETE FROM user_view WHERE id IN (SELECT id FROM user_view WHERE user_id=? ORDER BY viewed_at ASC LIMIT ?)",(uid,cnt-MAX_VIEWS))
            conn.commit()
    def get_history(self, uid, limit=20):
        with self._connect() as conn:
            rows = conn.execute("SELECT p.post_id,p.title,p.board,v.viewed_at FROM user_view v JOIN posts p ON p.post_id=v.post_id WHERE v.user_id=? AND p.status='published' ORDER BY v.viewed_at DESC LIMIT ?",(uid,limit)).fetchall()
        return [ViewItem(*r) for r in rows]
