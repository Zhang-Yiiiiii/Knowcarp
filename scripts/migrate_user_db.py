"""
用户数据库迁移脚本
运行: python scripts/migrate_user_db.py
"""
import sqlite3, os, sys
from pathlib import Path

def get_db_path():
    return Path(os.getenv("APP_SQLITE_PATH", "data/state/knowcarp.sqlite3"))

def get_conn(db_path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

DDL = """
CREATE TABLE IF NOT EXISTS users (
    user_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,
    role        TEXT NOT NULL CHECK(role IN ('user','admin')) DEFAULT 'user',
    status      TEXT NOT NULL CHECK(status IN ('active','disabled')) DEFAULT 'active',
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    last_login_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username);

CREATE TABLE IF NOT EXISTS user_profile (
    user_id       INTEGER PRIMARY KEY REFERENCES users(user_id),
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

CREATE TABLE IF NOT EXISTS user_follow (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(user_id),
    follow_user_id INTEGER NOT NULL REFERENCES users(user_id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_follow_uid_fid ON user_follow(user_id, follow_user_id);
CREATE INDEX IF NOT EXISTS idx_follow_fid ON user_follow(follow_user_id);

CREATE TABLE IF NOT EXISTS posts (
    post_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(user_id),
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
CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id);
CREATE INDEX IF NOT EXISTS idx_posts_board ON posts(board);
CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC);

CREATE TABLE IF NOT EXISTS post_comments (
    comment_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id           INTEGER NOT NULL REFERENCES posts(post_id),
    user_id           INTEGER NOT NULL REFERENCES users(user_id),
    parent_comment_id INTEGER REFERENCES post_comments(comment_id),
    content           TEXT NOT NULL,
    like_count        INTEGER NOT NULL DEFAULT 0,
    status            TEXT NOT NULL CHECK(status IN ('published','deleted')) DEFAULT 'published',
    created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments(post_id);
CREATE INDEX IF NOT EXISTS idx_comments_parent ON post_comments(parent_comment_id);

CREATE TABLE IF NOT EXISTS comment_likes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    comment_id INTEGER NOT NULL REFERENCES post_comments(comment_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid ON comment_likes(user_id, comment_id);
CREATE INDEX IF NOT EXISTS idx_clike_cid ON comment_likes(comment_id);

CREATE TABLE IF NOT EXISTS post_likes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    INTEGER NOT NULL REFERENCES posts(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_plike_uid_pid ON post_likes(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_plike_pid ON post_likes(post_id);

CREATE TABLE IF NOT EXISTS user_collect (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    INTEGER NOT NULL REFERENCES posts(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_collect_uid_pid ON user_collect(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_collect_pid ON user_collect(post_id);

CREATE TABLE IF NOT EXISTS user_view (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    INTEGER NOT NULL REFERENCES posts(post_id),
    viewed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_view_uid_pid ON user_view(user_id, post_id);

CREATE TABLE IF NOT EXISTS user_share (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    INTEGER NOT NULL REFERENCES posts(post_id),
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
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('users','user_profile','user_follow','posts','post_comments','comment_likes','post_likes','user_collect','user_view','user_share')"
        ).fetchall()
        print(f"[OK] {len(tables)} tables ready in {db_path}:")
        for t in sorted(tables): print(f"     - {t[0]}")
    except Exception as e:
        conn.rollback(); print(f"[FAIL] {e}"); raise
    finally:
        conn.close()

if __name__ == "__main__":
    migrate()
