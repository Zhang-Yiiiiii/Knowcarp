from sqlite3 import Connection, connect
from app.config import settings
from app.persistence.stats import incr_comment_like, decr_comment_like

class CommentLikeStore:
    def __init__(self): self._db_path = str(settings.app_sqlite_path)
    def _connect(self):
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn
    def like(self, uid, cid):
        with self._connect() as conn:
            try: conn.execute("INSERT INTO comment_likes(user_id,comment_id) VALUES(?,?)",(uid,cid)); incr_comment_like(conn,cid); conn.commit()
            except: pass
    def unlike(self, uid, cid):
        with self._connect() as conn:
            if conn.execute("DELETE FROM comment_likes WHERE user_id=? AND comment_id=?",(uid,cid)).rowcount > 0:
                decr_comment_like(conn,cid); conn.commit()
    def is_liked(self, uid, cid):
        with self._connect() as conn:
            return conn.execute("SELECT 1 FROM comment_likes WHERE user_id=? AND comment_id=?",(uid,cid)).fetchone() is not None
    def get_liked_comment_ids(self, uid, cids):
        if not cids: return set()
        ph = ",".join("?"*len(cids))
        with self._connect() as conn:
            return {r[0] for r in conn.execute(f"SELECT comment_id FROM comment_likes WHERE user_id=? AND comment_id IN ({ph})",[uid]+cids).fetchall()}
