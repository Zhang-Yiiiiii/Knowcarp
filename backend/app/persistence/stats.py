"""
冗余统计字段的事务内更新工具。

所有互动写入必须通过此模块更新关联的统计字段，保证：
1. 互动记录 INSERT/DELETE 与统计 +1/-1 在同一事务内
2. 提供校准函数用于后台修复计数偏移（参考 Discourse ensure_consistency）
"""
import sqlite3


# ============================================================
# 帖子互动统计
# ============================================================

def incr_post_like(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET like_count = like_count + 1 WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute(
            "UPDATE user_profile SET like_num = like_num + 1, updated_at = datetime('now','localtime') WHERE user_id = ?",
            (row[0],)
        )


def decr_post_like(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET like_count = MAX(0, like_count - 1) WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute(
            "UPDATE user_profile SET like_num = MAX(0, like_num - 1), updated_at = datetime('now','localtime') WHERE user_id = ?",
            (row[0],)
        )


def incr_post_collect(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET collect_count = collect_count + 1 WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute(
            "UPDATE user_profile SET collect_num = collect_num + 1, updated_at = datetime('now','localtime') WHERE user_id = ?",
            (row[0],)
        )


def decr_post_collect(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET collect_count = MAX(0, collect_count - 1) WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute(
            "UPDATE user_profile SET collect_num = MAX(0, collect_num - 1), updated_at = datetime('now','localtime') WHERE user_id = ?",
            (row[0],)
        )


def incr_post_share(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET share_count = share_count + 1 WHERE post_id = ?", (post_id,))


def incr_post_comment(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET comment_count = comment_count + 1 WHERE post_id = ?", (post_id,))


def decr_post_comment(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET comment_count = MAX(0, comment_count - 1) WHERE post_id = ?", (post_id,))


def incr_post_view(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET view_count = view_count + 1 WHERE post_id = ?", (post_id,))


# ============================================================
# 评论互动统计
# ============================================================

def incr_comment_like(conn: sqlite3.Connection, comment_id: int) -> None:
    conn.execute("UPDATE post_comment_v2 SET like_count = like_count + 1 WHERE comment_id = ?", (comment_id,))


def decr_comment_like(conn: sqlite3.Connection, comment_id: int) -> None:
    conn.execute("UPDATE post_comment_v2 SET like_count = MAX(0, like_count - 1) WHERE comment_id = ?", (comment_id,))


# ============================================================
# 关注统计
# ============================================================

def incr_follow_counts(conn: sqlite3.Connection, follower_id: int, followed_id: int) -> None:
    conn.execute(
        "UPDATE user_profile SET follow_count = follow_count + 1, updated_at = datetime('now','localtime') WHERE user_id = ?",
        (follower_id,)
    )
    conn.execute(
        "UPDATE user_profile SET fan_count = fan_count + 1, updated_at = datetime('now','localtime') WHERE user_id = ?",
        (followed_id,)
    )


def decr_follow_counts(conn: sqlite3.Connection, follower_id: int, followed_id: int) -> None:
    conn.execute(
        "UPDATE user_profile SET follow_count = MAX(0, follow_count - 1), updated_at = datetime('now','localtime') WHERE user_id = ?",
        (follower_id,)
    )
    conn.execute(
        "UPDATE user_profile SET fan_count = MAX(0, fan_count - 1), updated_at = datetime('now','localtime') WHERE user_id = ?",
        (followed_id,)
    )


# ============================================================
# 用户发帖统计
# ============================================================

def incr_user_post_count(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "UPDATE user_profile SET post_count = post_count + 1, updated_at = datetime('now','localtime') WHERE user_id = ?",
        (user_id,)
    )


def decr_user_post_count(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "UPDATE user_profile SET post_count = MAX(0, post_count - 1), updated_at = datetime('now','localtime') WHERE user_id = ?",
        (user_id,)
    )


# ============================================================
# 校准函数（Discourse ensure_consistency 模式）
# ============================================================

def recalibrate_post_like_count(conn: sqlite3.Connection, post_id: int) -> None:
    real = conn.execute("SELECT COUNT(*) FROM user_like_v2 WHERE post_id = ?", (post_id,)).fetchone()[0]
    conn.execute("UPDATE post_v2 SET like_count = ? WHERE post_id = ?", (real, post_id))


def recalibrate_post_collect_count(conn: sqlite3.Connection, post_id: int) -> None:
    real = conn.execute("SELECT COUNT(*) FROM user_collect WHERE post_id = ?", (post_id,)).fetchone()[0]
    conn.execute("UPDATE post_v2 SET collect_count = ? WHERE post_id = ?", (real, post_id))


def recalibrate_post_comment_count(conn: sqlite3.Connection, post_id: int) -> None:
    real = conn.execute(
        "SELECT COUNT(*) FROM post_comment_v2 WHERE post_id = ? AND status = 'published'", (post_id,)
    ).fetchone()[0]
    conn.execute("UPDATE post_v2 SET comment_count = ? WHERE post_id = ?", (real, post_id))


def recalibrate_user_profile(conn: sqlite3.Connection, user_id: int) -> None:
    like_num = conn.execute(
        "SELECT COALESCE(SUM(p.like_count), 0) FROM post_v2 p WHERE p.user_id = ? AND p.status = 'published'",
        (user_id,)
    ).fetchone()[0]
    collect_num = conn.execute(
        "SELECT COALESCE(SUM(p.collect_count), 0) FROM post_v2 p WHERE p.user_id = ? AND p.status = 'published'",
        (user_id,)
    ).fetchone()[0]
    post_count = conn.execute(
        "SELECT COUNT(*) FROM post_v2 WHERE user_id = ? AND status = 'published'",
        (user_id,)
    ).fetchone()[0]
    follow_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    fan_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE follow_user_id = ?", (user_id,)
    ).fetchone()[0]
    conn.execute(
        """UPDATE user_profile
           SET like_num = ?, collect_num = ?, post_count = ?, follow_count = ?, fan_count = ?,
               updated_at = datetime('now','localtime')
           WHERE user_id = ?""",
        (like_num, collect_num, post_count, follow_count, fan_count, user_id)
    )


def recalibrate_all(conn: sqlite3.Connection) -> dict:
    """全量校准所有冗余统计字段，返回修复计数"""
    fixes = {"posts": 0, "profiles": 0, "comments": 0}

    posts = conn.execute("SELECT post_id FROM post_v2").fetchall()
    for (pid,) in posts:
        real_l = conn.execute("SELECT COUNT(*) FROM user_like_v2 WHERE post_id = ?", (pid,)).fetchone()[0]
        cur_l = conn.execute("SELECT like_count FROM post_v2 WHERE post_id = ?", (pid,)).fetchone()[0]
        if real_l != cur_l:
            conn.execute("UPDATE post_v2 SET like_count = ? WHERE post_id = ?", (real_l, pid))
            fixes["posts"] += 1

        real_c = conn.execute("SELECT COUNT(*) FROM user_collect WHERE post_id = ?", (pid,)).fetchone()[0]
        cur_c = conn.execute("SELECT collect_count FROM post_v2 WHERE post_id = ?", (pid,)).fetchone()[0]
        if real_c != cur_c:
            conn.execute("UPDATE post_v2 SET collect_count = ? WHERE post_id = ?", (real_c, pid))
            fixes["posts"] += 1

        real_cm = conn.execute(
            "SELECT COUNT(*) FROM post_comment_v2 WHERE post_id = ? AND status = 'published'", (pid,)
        ).fetchone()[0]
        cur_cm = conn.execute("SELECT comment_count FROM post_v2 WHERE post_id = ?", (pid,)).fetchone()[0]
        if real_cm != cur_cm:
            conn.execute("UPDATE post_v2 SET comment_count = ? WHERE post_id = ?", (real_cm, pid))
            fixes["posts"] += 1

    users = conn.execute("SELECT user_id FROM user_v2").fetchall()
    for (uid,) in users:
        recalibrate_user_profile(conn, uid)
        fixes["profiles"] += 1

    comments = conn.execute("SELECT comment_id FROM post_comment_v2").fetchall()
    for (cid,) in comments:
        real = conn.execute("SELECT COUNT(*) FROM comment_like WHERE comment_id = ?", (cid,)).fetchone()[0]
        cur = conn.execute("SELECT like_count FROM post_comment_v2 WHERE comment_id = ?", (cid,)).fetchone()[0]
        if real != cur:
            conn.execute("UPDATE post_comment_v2 SET like_count = ? WHERE comment_id = ?", (real, cid))
            fixes["comments"] += 1

    conn.commit()
    return fixes
