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


# ---- 校准函数（Discourse ensure_consistency 模式）----

def recalibrate_user_profile(conn, user_id):
    """全量重算 user_profile 所有统计字段。"""
    like_num = conn.execute(
        "SELECT COALESCE(SUM(p.like_count), 0) FROM posts p WHERE p.user_id=? AND p.status='published'",
        (user_id,)
    ).fetchone()[0]
    collect_num = conn.execute(
        "SELECT COALESCE(SUM(p.collect_count), 0) FROM posts p WHERE p.user_id=? AND p.status='published'",
        (user_id,)
    ).fetchone()[0]
    post_count = conn.execute(
        "SELECT COUNT(*) FROM posts WHERE user_id=? AND status='published'",
        (user_id,)
    ).fetchone()[0]
    follow_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE user_id=?", (user_id,)
    ).fetchone()[0]
    fan_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE follow_user_id=?", (user_id,)
    ).fetchone()[0]
    conn.execute(
        """UPDATE user_profile
           SET like_num=?, collect_num=?, post_count=?, follow_count=?, fan_count=?,
               updated_at=datetime('now','localtime')
           WHERE user_id=?""",
        (like_num, collect_num, post_count, follow_count, fan_count, user_id)
    )


def recalibrate_post_counters(conn, post_id):
    """用实际记录数校准单帖 redundant counters。"""
    like_count = conn.execute(
        "SELECT COUNT(*) FROM post_likes WHERE post_id=?", (post_id,)
    ).fetchone()[0]
    collect_count = conn.execute(
        "SELECT COUNT(*) FROM user_collect WHERE post_id=?", (post_id,)
    ).fetchone()[0]
    comment_count = conn.execute(
        "SELECT COUNT(*) FROM post_comments WHERE post_id=? AND status='published'", (post_id,)
    ).fetchone()[0]
    share_count = conn.execute(
        "SELECT COUNT(*) FROM user_share WHERE post_id=?", (post_id,)
    ).fetchone()[0]
    conn.execute(
        """UPDATE posts
           SET like_count=?, collect_count=?, comment_count=?, share_count=?,
               updated_at=datetime('now','localtime')
           WHERE post_id=?""",
        (like_count, collect_count, comment_count, share_count, post_id)
    )


def recalibrate_all(conn):
    """全量校准所有 user_profile 和 posts 冗余统计。"""
    users = conn.execute("SELECT user_id FROM users").fetchall()
    for (uid,) in users:
        recalibrate_user_profile(conn, uid)

    posts = conn.execute("SELECT post_id FROM posts").fetchall()
    for (pid,) in posts:
        recalibrate_post_counters(conn, pid)

    conn.commit()
    return len(users), len(posts)
