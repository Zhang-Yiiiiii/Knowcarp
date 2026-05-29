"""
用户数据库迁移脚本
运行: python scripts/migrate_user_db.py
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
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('users','user_profile','user_follow')"
        ).fetchall()
        print(f"[OK] {len(tables)} tables ready in {db_path}:")
        for t in sorted(tables):
            print(f"     - {t[0]}")
    except Exception as e:
        conn.rollback()
        print(f"[FAIL] {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
