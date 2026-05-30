"""Redundant counter updates — all in-transaction with the write that triggers them."""
import sqlite3

def incr_post_like(conn, post_id):
    conn.execute("UPDATE posts SET like_count=like_count+1 WHERE post_id=?", (post_id,))
    row = conn.execute("SELECT user_id FROM posts WHERE post_id=?", (post_id,)).fetchone()
    if row: conn.execute("UPDATE user_profile SET like_num=like_num+1, updated_at=datetime('now','localtime') WHERE user_id=?", (row[0],))

def decr_post_like(conn, post_id):
    conn.execute("UPDATE posts SET like_count=MAX(0,like_count-1) WHERE post_id=?", (post_id,))
    row = conn.execute("SELECT user_id FROM posts WHERE post_id=?", (post_id,)).fetchone()
    if row: conn.execute("UPDATE user_profile SET like_num=MAX(0,like_num-1), updated_at=datetime('now','localtime') WHERE user_id=?", (row[0],))

def incr_post_collect(conn, post_id):
    conn.execute("UPDATE posts SET collect_count=collect_count+1 WHERE post_id=?", (post_id,))
    row = conn.execute("SELECT user_id FROM posts WHERE post_id=?", (post_id,)).fetchone()
    if row: conn.execute("UPDATE user_profile SET collect_num=collect_num+1, updated_at=datetime('now','localtime') WHERE user_id=?", (row[0],))

def decr_post_collect(conn, post_id):
    conn.execute("UPDATE posts SET collect_count=MAX(0,collect_count-1) WHERE post_id=?", (post_id,))
    row = conn.execute("SELECT user_id FROM posts WHERE post_id=?", (post_id,)).fetchone()
    if row: conn.execute("UPDATE user_profile SET collect_num=MAX(0,collect_num-1), updated_at=datetime('now','localtime') WHERE user_id=?", (row[0],))

def incr_post_share(conn, post_id): conn.execute("UPDATE posts SET share_count=share_count+1 WHERE post_id=?", (post_id,))
def incr_post_comment(conn, post_id): conn.execute("UPDATE posts SET comment_count=comment_count+1 WHERE post_id=?", (post_id,))
def decr_post_comment(conn, post_id): conn.execute("UPDATE posts SET comment_count=MAX(0,comment_count-1) WHERE post_id=?", (post_id,))
def incr_post_view(conn, post_id): conn.execute("UPDATE posts SET view_count=view_count+1 WHERE post_id=?", (post_id,))
def incr_comment_like(conn, comment_id): conn.execute("UPDATE post_comments SET like_count=like_count+1 WHERE comment_id=?", (comment_id,))
def decr_comment_like(conn, comment_id): conn.execute("UPDATE post_comments SET like_count=MAX(0,like_count-1) WHERE comment_id=?", (comment_id,))
def incr_follow_counts(conn, fid, tid):
    conn.execute("UPDATE user_profile SET follow_count=follow_count+1, updated_at=datetime('now','localtime') WHERE user_id=?", (fid,))
    conn.execute("UPDATE user_profile SET fan_count=fan_count+1, updated_at=datetime('now','localtime') WHERE user_id=?", (tid,))
def decr_follow_counts(conn, fid, tid):
    conn.execute("UPDATE user_profile SET follow_count=MAX(0,follow_count-1), updated_at=datetime('now','localtime') WHERE user_id=?", (fid,))
    conn.execute("UPDATE user_profile SET fan_count=MAX(0,fan_count-1), updated_at=datetime('now','localtime') WHERE user_id=?", (tid,))
def incr_user_post_count(conn, uid): conn.execute("UPDATE user_profile SET post_count=post_count+1, updated_at=datetime('now','localtime') WHERE user_id=?", (uid,))
def decr_user_post_count(conn, uid): conn.execute("UPDATE user_profile SET post_count=MAX(0,post_count-1), updated_at=datetime('now','localtime') WHERE user_id=?", (uid,))
