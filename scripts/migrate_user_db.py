"""
幂等用户数据库迁移器
=====================
对已有表执行 ALTER TABLE 补齐列，创建新表，迁移评论点赞数据。
可重复安全运行 — 已存在的列和表自动跳过。

运行: python scripts/migrate_user_db.py
"""
import sqlite3
import os
import sys
from pathlib import Path


def get_db_path():
    return Path(os.getenv("APP_SQLITE_PATH", "data/state/knowcarp.sqlite3"))


def get_conn(db_path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def column_exists(conn, table, column):
    """检查表中是否存在指定列。"""
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    return column in cols


def table_exists(conn, table):
    """检查表是否存在。"""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def add_column(conn, table, column_def):
    """安全添加列 — 如果列已存在则跳过。"""
    col_name = column_def.split()[0]
    if column_exists(conn, table, col_name):
        return False
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
    return True


# ---- 新表 DDL（post_id 统一为 TEXT 类型）----

NEW_TABLES_DDL = """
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

CREATE TABLE IF NOT EXISTS comment_likes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    comment_id TEXT NOT NULL REFERENCES post_comments(comment_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid ON comment_likes(user_id, comment_id);
CREATE INDEX IF NOT EXISTS idx_clike_cid ON comment_likes(comment_id);

CREATE TABLE IF NOT EXISTS user_collect (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    TEXT NOT NULL REFERENCES posts(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_collect_uid_pid ON user_collect(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_collect_pid ON user_collect(post_id);

CREATE TABLE IF NOT EXISTS user_view (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    TEXT NOT NULL REFERENCES posts(post_id),
    viewed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_view_uid_pid ON user_view(user_id, post_id);

CREATE TABLE IF NOT EXISTS user_share (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    post_id    TEXT NOT NULL REFERENCES posts(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_share_uid_pid ON user_share(user_id, post_id);
"""


def ensure_users_table(conn):
    """创建或修复 users 表。"""
    if not table_exists(conn, "users"):
        print("[users] Creating new table...")
        conn.execute("""
            CREATE TABLE users (
                user_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                username    TEXT NOT NULL UNIQUE,
                password    TEXT NOT NULL,
                role        TEXT NOT NULL CHECK(role IN ('user','admin')) DEFAULT 'user',
                status      TEXT NOT NULL CHECK(status IN ('active','disabled')) DEFAULT 'active',
                created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                last_login_at TEXT
            )
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username)")
        return

    print("[users] Upgrading existing table...")
    if column_exists(conn, "users", "id") and not column_exists(conn, "users", "user_id"):
        conn.execute("ALTER TABLE users RENAME COLUMN id TO user_id")
        print("  RENAME id -> user_id")

    if add_column(conn, "users", "last_login_at TEXT"):
        print("  ADD last_login_at")


def ensure_posts_table(conn):
    """创建或补齐 posts 表。"""
    if not table_exists(conn, "posts"):
        print("[posts] Creating new table...")
        conn.execute("""
            CREATE TABLE posts (
                post_id       TEXT PRIMARY KEY,
                user_id       INTEGER REFERENCES users(user_id),
                board         TEXT NOT NULL,
                title         TEXT NOT NULL,
                content       TEXT NOT NULL,
                author_name   TEXT NOT NULL DEFAULT '',
                author_user_id TEXT,
                view_count    INTEGER NOT NULL DEFAULT 0,
                like_count    INTEGER NOT NULL DEFAULT 0,
                collect_count INTEGER NOT NULL DEFAULT 0,
                share_count   INTEGER NOT NULL DEFAULT 0,
                comment_count INTEGER NOT NULL DEFAULT 0,
                status        TEXT NOT NULL DEFAULT 'published',
                created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_board ON posts(board)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC)")
        return

    print("[posts] Upgrading existing table...")
    # SQLite ALTER TABLE ADD COLUMN 只支持恒定默认值
    columns_to_add = [
        ("user_id", "INTEGER REFERENCES users(user_id)"),
        ("view_count", "INTEGER NOT NULL DEFAULT 0"),
        ("collect_count", "INTEGER NOT NULL DEFAULT 0"),
        ("share_count", "INTEGER NOT NULL DEFAULT 0"),
        ("status", "TEXT NOT NULL DEFAULT 'published'"),
        ("updated_at", "TEXT NOT NULL DEFAULT ''"),
    ]

    for col_name, col_def in columns_to_add:
        if add_column(conn, "posts", f"{col_name} {col_def}"):
            print(f"  ADD {col_name}")

    for idx_sql in [
        "CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_posts_board ON posts(board)",
        "CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC)",
    ]:
        conn.execute(idx_sql)


def ensure_post_comments_table(conn):
    """创建或补齐 post_comments 表。"""
    if not table_exists(conn, "post_comments"):
        print("[post_comments] Creating new table...")
        conn.execute("""
            CREATE TABLE post_comments (
                comment_id        TEXT PRIMARY KEY,
                post_id           TEXT NOT NULL REFERENCES posts(post_id),
                user_id           INTEGER REFERENCES users(user_id),
                parent_comment_id TEXT REFERENCES post_comments(comment_id),
                author_name       TEXT NOT NULL DEFAULT '',
                content           TEXT NOT NULL,
                like_count        INTEGER NOT NULL DEFAULT 0,
                status            TEXT NOT NULL DEFAULT 'published',
                featured          INTEGER NOT NULL DEFAULT 0,
                created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments(post_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_parent ON post_comments(parent_comment_id)")
        return

    print("[post_comments] Upgrading existing table...")
    if add_column(conn, "post_comments", "user_id INTEGER REFERENCES users(user_id)"):
        print("  ADD user_id")

    if add_column(conn, "post_comments", "status TEXT NOT NULL DEFAULT 'published'"):
        print("  ADD status")

    if not column_exists(conn, "post_comments", "like_count"):
        conn.execute("ALTER TABLE post_comments ADD COLUMN like_count INTEGER NOT NULL DEFAULT 0")
        print("  ADD like_count (was missing)")

    for idx_sql in [
        "CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments(post_id)",
        "CREATE INDEX IF NOT EXISTS idx_comments_parent ON post_comments(parent_comment_id)",
    ]:
        conn.execute(idx_sql)


def ensure_post_likes_table(conn):
    """创建 post_likes 表（如不存在）。已有旧表则保持不动。"""
    if not table_exists(conn, "post_likes"):
        print("[post_likes] Creating new table...")
        conn.execute("""
            CREATE TABLE post_likes (
                post_id    TEXT NOT NULL REFERENCES posts(post_id),
                user_id    INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (post_id, user_id)
            )
        """)
    else:
        print("[post_likes] Table exists, skipping (managed by post_store)")


def ensure_post_events_table(conn):
    """创建 post_events 表（如不存在）。"""
    if not table_exists(conn, "post_events"):
        print("[post_events] Creating new table...")
        conn.execute("""
            CREATE TABLE post_events (
                event_id   TEXT PRIMARY KEY,
                post_id    TEXT NOT NULL REFERENCES posts(post_id),
                user_id    TEXT NOT NULL,
                event_type TEXT NOT NULL,
                scene      TEXT NOT NULL,
                dwell_ms   INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_post_events_user_type_post ON post_events(user_id, event_type, post_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_post_events_type_post ON post_events(event_type, post_id)")
    else:
        print("[post_events] Table exists, skipping")


def migrate_comment_likes_data(conn):
    """将 post_comment_likes 数据迁入 comment_likes，然后删除旧表。"""
    if not table_exists(conn, "post_comment_likes"):
        print("[comment_likes] post_comment_likes table not found, skipping data migration")
        return

    count = conn.execute("SELECT COUNT(*) FROM post_comment_likes").fetchone()[0]
    print(f"[comment_likes] Found {count} rows in post_comment_likes")

    if count > 0:
        # 先确保 comment_likes 表存在
        conn.execute("""
            CREATE TABLE IF NOT EXISTS comment_likes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    TEXT NOT NULL,
                comment_id TEXT NOT NULL REFERENCES post_comments(comment_id),
                created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            )
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid ON comment_likes(user_id, comment_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_clike_cid ON comment_likes(comment_id)")

        # 迁移数据：跳过已存在的 (user_id, comment_id) 组合
        conn.execute("""
            INSERT OR IGNORE INTO comment_likes (user_id, comment_id, created_at)
            SELECT user_id, comment_id, created_at FROM post_comment_likes
        """)
        migrated = conn.execute("SELECT COUNT(*) FROM comment_likes").fetchone()[0]
        print(f"  Migrated {migrated} rows to comment_likes")

    conn.execute("DROP TABLE post_comment_likes")
    print("  DROP post_comment_likes")


def create_new_tables(conn):
    """创建 6 张新表。"""
    print("[new tables] Creating...")
    conn.executescript(NEW_TABLES_DDL)

    new_table_names = [
        "user_profile", "user_follow", "comment_likes",
        "user_collect", "user_view", "user_share",
    ]
    for t in new_table_names:
        exists = table_exists(conn, t)
        print(f"  {t}: {'OK' if exists else 'MISSING!'}")


def verify(conn):
    """运行完整性检查。"""
    print("\n[verify] Running checks...")

    integrity = conn.execute("PRAGMA integrity_check").fetchone()
    print(f"  integrity_check: {integrity[0]}")

    fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
    if fk_issues:
        print(f"  foreign_key_check: {len(fk_issues)} issue(s) - {fk_issues[:5]}")
    else:
        print("  foreign_key_check: OK")

    # 关键表列信息
    for table in ["users", "posts", "post_comments", "comment_likes",
                  "user_profile", "user_follow", "user_collect", "user_view", "user_share"]:
        if table_exists(conn, table):
            cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
            col_names = [c[1] for c in cols]
            print(f"  {table} columns: {', '.join(col_names)}")
        else:
            print(f"  {table}: MISSING")

    # 行数
    for table in ["users", "posts", "post_comments", "comment_likes",
                  "post_likes", "post_events"]:
        if table_exists(conn, table):
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  {table} rows: {count}")


def migrate():
    repo_root = Path(__file__).resolve().parent.parent
    os.chdir(str(repo_root))
    sys.path.insert(0, str(repo_root))

    db_path = get_db_path()
    print(f"[migrate] Database: {db_path}")
    conn = get_conn(db_path)

    try:
        # Phase 1: 确保核心表存在并补齐列
        ensure_users_table(conn)
        ensure_posts_table(conn)
        ensure_post_comments_table(conn)
        ensure_post_likes_table(conn)
        ensure_post_events_table(conn)
        conn.commit()

        # Phase 2: 创建新表
        create_new_tables(conn)
        conn.commit()

        # Phase 3: 评论点赞数据迁移
        migrate_comment_likes_data(conn)
        conn.commit()

        # Phase 4: 验证
        verify(conn)

        print("\n[DONE] Migration completed successfully.")
    except Exception as e:
        conn.rollback()
        print(f"\n[FAIL] {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
