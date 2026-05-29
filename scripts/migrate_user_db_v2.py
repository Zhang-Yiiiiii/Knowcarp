"""
用户数据库 v2 迁移脚本
从单表 users → 10 表完整用户中心
运行: python scripts/migrate_user_db_v2.py
"""
import sqlite3
import os
import sys
from pathlib import Path


def get_db_path():
    env_path = os.getenv("APP_SQLITE_PATH", "data/state/knowcarp.sqlite3")
    return Path(env_path)


def get_conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


DDL = """
-- ============================================================
-- 用户模块
-- ============================================================

CREATE TABLE IF NOT EXISTS user_v2 (
    user_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,
    role        TEXT NOT NULL CHECK(role IN ('user','admin')) DEFAULT 'user',
    status      TEXT NOT NULL CHECK(status IN ('active','disabled')) DEFAULT 'active',
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    last_login_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_user_v2_username ON user_v2(username);

CREATE TABLE IF NOT EXISTS user_profile (
    user_id       INTEGER PRIMARY KEY REFERENCES user_v2(user_id),
    nickname      TEXT NOT NULL DEFAULT '',
    avatar        TEXT DEFAULT '',
    bio           TEXT DEFAULT '',
    like_num      INTEGER NOT NULL DEFAULT 0,
    collect_num   INTEGER NOT NULL DEFAULT 0,
    post_count    INTEGER NOT NULL DEFAULT 0,
    follow_count  INTEGER NOT NULL DEFAULT 0,
    fan_count     INTEGER NOT NULL DEFAULT 0,
    updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ============================================================
-- 社交模块
-- ============================================================

CREATE TABLE IF NOT EXISTS user_follow (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES user_v2(user_id),
    follow_user_id INTEGER NOT NULL REFERENCES user_v2(user_id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_follow_uid_fid ON user_follow(user_id, follow_user_id);
CREATE INDEX IF NOT EXISTS idx_follow_fid ON user_follow(follow_user_id);

-- ============================================================
-- 内容模块
-- ============================================================

CREATE TABLE IF NOT EXISTS post_v2 (
    post_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES user_v2(user_id),
    board         TEXT NOT NULL,
    title         TEXT NOT NULL,
    content       TEXT NOT NULL,
    view_count    INTEGER NOT NULL DEFAULT 0,
    like_count    INTEGER NOT NULL DEFAULT 0,
    collect_count INTEGER NOT NULL DEFAULT 0,
    share_count   INTEGER NOT NULL DEFAULT 0,
    comment_count INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL CHECK(status IN ('published','deleted')) DEFAULT 'published',
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_post_v2_user ON post_v2(user_id);
CREATE INDEX IF NOT EXISTS idx_post_v2_board ON post_v2(board);
CREATE INDEX IF NOT EXISTS idx_post_v2_created ON post_v2(created_at DESC);

CREATE TABLE IF NOT EXISTS post_comment_v2 (
    comment_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id           INTEGER NOT NULL REFERENCES post_v2(post_id),
    user_id           INTEGER NOT NULL REFERENCES user_v2(user_id),
    parent_comment_id INTEGER REFERENCES post_comment_v2(comment_id),
    content           TEXT NOT NULL,
    like_count        INTEGER NOT NULL DEFAULT 0,
    status            TEXT NOT NULL CHECK(status IN ('published','deleted')) DEFAULT 'published',
    created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_comment_v2_post ON post_comment_v2(post_id);
CREATE INDEX IF NOT EXISTS idx_comment_v2_parent ON post_comment_v2(parent_comment_id);

-- ============================================================
-- 互动模块
-- ============================================================

CREATE TABLE IF NOT EXISTS comment_like (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    comment_id INTEGER NOT NULL REFERENCES post_comment_v2(comment_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid ON comment_like(user_id, comment_id);
CREATE INDEX IF NOT EXISTS idx_clike_cid ON comment_like(comment_id);

CREATE TABLE IF NOT EXISTS user_like_v2 (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ulike_uid_pid ON user_like_v2(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_ulike_pid ON user_like_v2(post_id);

CREATE TABLE IF NOT EXISTS user_collect (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_collect_uid_pid ON user_collect(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_collect_pid ON user_collect(post_id);

CREATE TABLE IF NOT EXISTS user_view (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    viewed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_view_uid_pid ON user_view(user_id, post_id);

CREATE TABLE IF NOT EXISTS user_share (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_share_uid_pid ON user_share(user_id, post_id);
"""


def migrate():
    repo_root = Path(__file__).resolve().parent.parent
    os.chdir(str(repo_root))
    sys.path.insert(0, str(repo_root))

    db_path = get_db_path()
    conn = get_conn(db_path)
    try:
        conn.executescript(DDL)
        conn.commit()
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%v2%' OR name IN ('user_profile','user_follow','user_collect','user_view','user_share','comment_like'))"
        ).fetchall()
        print(f"[OK] {len(tables)} tables created in {db_path}:")
        for t in sorted(tables):
            print(f"     - {t[0]}")
    except Exception as e:
        conn.rollback()
        print(f"[FAIL] {e}")
        raise
    finally:
        conn.close()


def migrate_data(conn: sqlite3.Connection) -> None:
    """Migrate data from old tables to v2 tables (idempotent via INSERT OR IGNORE)."""
    import bcrypt

    # ---- users → user_v2 + user_profile ----
    try:
        old_users = conn.execute(
            "SELECT id, username, password, display_name, avatar, role, bio, status, created_at, updated_at FROM users"
        ).fetchall()
        if old_users:
            for u in old_users:
                uid, uname, pwd, dname, av, role, bio, status, cat, uat = u
                conn.execute(
                    "INSERT OR IGNORE INTO user_v2(user_id, username, password, role, status, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
                    (uid, uname, pwd, role, status, cat, uat),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO user_profile(user_id, nickname, avatar, bio) VALUES(?,?,?,?)",
                    (uid, dname or uname, av or "", bio or ""),
                )
            conn.commit()
            print(f"     users: {len(old_users)} rows migrated")
    except sqlite3.OperationalError:
        pass  # old table doesn't exist or has different columns

    # ---- posts → post_v2 ----
    try:
        old_posts = conn.execute(
            "SELECT post_id, user_id, board, title, content, view_count, like_count, comment_count, created_at FROM posts"
        ).fetchall()
        if old_posts:
            for p in old_posts:
                pid, uid, board, title, content, vc, lc, cc, cat = p
                conn.execute(
                    "INSERT OR IGNORE INTO post_v2(post_id, user_id, board, title, content, view_count, like_count, comment_count, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (pid, uid, board, title, content, vc, lc, cc, cat),
                )
            conn.commit()
            print(f"     posts: {len(old_posts)} rows migrated")
    except sqlite3.OperationalError:
        pass

    # ---- post_comments → post_comment_v2 ----
    try:
        old_comments = conn.execute(
            "SELECT comment_id, post_id, user_id, parent_comment_id, content, like_count, created_at FROM post_comments"
        ).fetchall()
        if old_comments:
            for c in old_comments:
                cid, pid, uid, parent, content, lc, cat = c
                conn.execute(
                    "INSERT OR IGNORE INTO post_comment_v2(comment_id, post_id, user_id, parent_comment_id, content, like_count, created_at) VALUES(?,?,?,?,?,?,?)",
                    (cid, pid, uid, parent, content, lc, cat),
                )
            conn.commit()
            print(f"     comments: {len(old_comments)} rows migrated")
    except sqlite3.OperationalError:
        pass

    # ---- post_likes → user_like_v2 ----
    try:
        old_likes = conn.execute(
            "SELECT user_id, post_id, created_at FROM post_likes"
        ).fetchall()
        if old_likes:
            for lk in old_likes:
                uid, pid, cat = lk
                conn.execute(
                    "INSERT OR IGNORE INTO user_like_v2(user_id, post_id, created_at) VALUES(?,?,?)",
                    (uid, pid, cat),
                )
            conn.commit()
            print(f"     post_likes: {len(old_likes)} rows migrated")
    except sqlite3.OperationalError:
        pass

    # ---- post_comment_likes → comment_like ----
    try:
        old_clikes = conn.execute(
            "SELECT user_id, comment_id, created_at FROM post_comment_likes"
        ).fetchall()
        if old_clikes:
            for cl in old_clikes:
                uid, cid, cat = cl
                conn.execute(
                    "INSERT OR IGNORE INTO comment_like(user_id, comment_id, created_at) VALUES(?,?,?)",
                    (uid, cid, cat),
                )
            conn.commit()
            print(f"     comment_likes: {len(old_clikes)} rows migrated")
    except sqlite3.OperationalError:
        pass

    print("  [OK] Data migration complete")


if __name__ == "__main__":
    migrate()
    # Auto-run data migration if old tables exist
    conn = get_conn(get_db_path())
    try:
        old_users = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        if old_users:
            print("\n[INFO] Old 'users' table detected, running data migration...")
            migrate_data(conn)
    finally:
        conn.close()
