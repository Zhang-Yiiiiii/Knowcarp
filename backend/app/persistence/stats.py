"""
冗余统计字段的事务内更新工具。

所有互动写入必须通过此模块更新关联的统计字段，保证：
1. 互动记录 INSERT/DELETE 与统计 +1/-1 在同一事务内
2. 提供校准函数用于后台修复计数偏移（参考 Discourse ensure_consistency）
"""
import sqlite3


# ---- 关注统计 ----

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


# ---- 发帖统计 ----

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


# ---- 校准 ----

def recalibrate_user_profile(conn: sqlite3.Connection, user_id: int) -> None:
    """全量重算 user_profile 所有统计字段"""
    follow_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    fan_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE follow_user_id = ?", (user_id,)
    ).fetchone()[0]
    conn.execute(
        """UPDATE user_profile
           SET follow_count = ?, fan_count = ?,
               updated_at = datetime('now','localtime')
           WHERE user_id = ?""",
        (follow_count, fan_count, user_id)
    )


def recalibrate_all_profiles(conn: sqlite3.Connection) -> int:
    """校准所有 user_profile 的关注/粉丝统计"""
    users = conn.execute("SELECT user_id FROM users").fetchall()
    for (uid,) in users:
        recalibrate_user_profile(conn, uid)
    conn.commit()
    return len(users)
