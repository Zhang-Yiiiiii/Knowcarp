"""Posts + comments CRUD with new schema (INTEGER PKs)."""
from dataclasses import dataclass
from sqlite3 import Connection, connect
from typing import Optional
from app.config import settings
from app.persistence.stats import incr_post_view, incr_post_comment, decr_post_comment, incr_user_post_count

@dataclass(frozen=True)
class PostEntry:
    post_id: int; user_id: int; board: str; title: str; content: str
    view_count: int; like_count: int; collect_count: int; share_count: int; comment_count: int
    status: str; created_at: str; updated_at: str

@dataclass(frozen=True)
class CommentEntry:
    comment_id: int; post_id: int; user_id: int; parent_comment_id: Optional[int]
    content: str; like_count: int; status: str; created_at: str

class ContentStore:
    def __init__(self): self._db_path = str(settings.app_sqlite_path)
    def _connect(self) -> Connection:
        conn = connect(self._db_path); conn.row_factory = lambda _c, row: row
        conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA foreign_keys=ON")
        return conn
    def create_post(self, uid, board, title, content):
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO posts(user_id,board,title,content) VALUES(?,?,?,?)", (uid, board, title, content))
            incr_user_post_count(conn, uid); conn.commit()
            return self.get_post(cur.lastrowid)
    def get_post(self, pid):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM posts WHERE post_id=?", (pid,)).fetchone()
            return PostEntry(*row) if row else None
    def increment_view(self, pid):
        with self._connect() as conn: incr_post_view(conn, pid); conn.commit()
    def soft_delete_post(self, pid):
        with self._connect() as conn:
            cur = conn.execute("UPDATE posts SET status='deleted',updated_at=datetime('now','localtime') WHERE post_id=? AND status='published'", (pid,))
            conn.commit(); return cur.rowcount > 0
    def create_comment(self, pid, uid, content, parent_cid=None):
        with self._connect() as conn:
            if parent_cid is not None:
                p = conn.execute("SELECT parent_comment_id FROM post_comments WHERE comment_id=?", (parent_cid,)).fetchone()
                if p and p[0] is not None: raise ValueError("Cannot reply to a reply")
            cur = conn.execute("INSERT INTO post_comments(post_id,user_id,content,parent_comment_id) VALUES(?,?,?,?)", (pid, uid, content, parent_cid))
            incr_post_comment(conn, pid); conn.commit()
            return self.get_comment(cur.lastrowid)
    def get_comment(self, cid):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM post_comments WHERE comment_id=?", (cid,)).fetchone()
            return CommentEntry(*row) if row else None
    def get_comments(self, pid, parent_cid=None):
        with self._connect() as conn:
            if parent_cid is None:
                rows = conn.execute("SELECT * FROM post_comments WHERE post_id=? AND parent_comment_id IS NULL AND status='published' ORDER BY created_at DESC", (pid,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM post_comments WHERE parent_comment_id=? AND status='published' ORDER BY created_at ASC", (parent_cid,)).fetchall()
            return [CommentEntry(*r) for r in rows]
    def soft_delete_comment(self, cid):
        with self._connect() as conn:
            row = conn.execute("SELECT post_id,status FROM post_comments WHERE comment_id=?", (cid,)).fetchone()
            if not row or row[1] == "deleted": return False
            conn.execute("UPDATE post_comments SET status='deleted' WHERE comment_id=?", (cid,))
            decr_post_comment(conn, row[0]); conn.commit()
            return True
