"""stats 工具测试 — 增量减量 + 校准函数。"""
import pytest
import sqlite3


@pytest.fixture
def conn():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            last_login_at TEXT
        );
        CREATE TABLE user_profile (
            user_id INTEGER PRIMARY KEY REFERENCES users(user_id),
            nickname TEXT NOT NULL DEFAULT '',
            avatar TEXT DEFAULT '',
            bio TEXT DEFAULT '',
            like_num INTEGER NOT NULL DEFAULT 0,
            collect_num INTEGER NOT NULL DEFAULT 0,
            post_count INTEGER NOT NULL DEFAULT 0,
            follow_count INTEGER NOT NULL DEFAULT 0,
            fan_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE posts (
            post_id TEXT PRIMARY KEY,
            user_id INTEGER REFERENCES users(user_id),
            board TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            view_count INTEGER NOT NULL DEFAULT 0,
            like_count INTEGER NOT NULL DEFAULT 0,
            collect_count INTEGER NOT NULL DEFAULT 0,
            share_count INTEGER NOT NULL DEFAULT 0,
            comment_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'published',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE post_comments (
            comment_id TEXT PRIMARY KEY,
            post_id TEXT NOT NULL,
            user_id INTEGER,
            content TEXT NOT NULL,
            like_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'published',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE user_follow (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            follow_user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE post_likes (
            post_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (post_id, user_id)
        );

        INSERT INTO users(user_id,username,password) VALUES(1,'u1','pw');
        INSERT INTO user_profile(user_id,nickname) VALUES(1,'U1');
        INSERT INTO posts(post_id,user_id,board,title,content) VALUES('p1',1,'chat','T','Hello');
    """)
    yield db
    db.close()


class TestStats:
    def test_incr_decr_post_like(self, conn):
        from app.persistence.stats import incr_post_like, decr_post_like
        incr_post_like(conn, 'p1')
        post = conn.execute("SELECT like_count FROM posts WHERE post_id='p1'").fetchone()
        assert post[0] == 1
        decr_post_like(conn, 'p1')
        post = conn.execute("SELECT like_count FROM posts WHERE post_id='p1'").fetchone()
        assert post[0] == 0

    def test_incr_decr_post_collect(self, conn):
        from app.persistence.stats import incr_post_collect, decr_post_collect
        incr_post_collect(conn, 'p1')
        post = conn.execute("SELECT collect_count FROM posts WHERE post_id='p1'").fetchone()
        assert post[0] == 1
        decr_post_collect(conn, 'p1')
        post = conn.execute("SELECT collect_count FROM posts WHERE post_id='p1'").fetchone()
        assert post[0] == 0

    def test_incr_post_view(self, conn):
        from app.persistence.stats import incr_post_view
        incr_post_view(conn, 'p1')
        post = conn.execute("SELECT view_count FROM posts WHERE post_id='p1'").fetchone()
        assert post[0] == 1

    def test_incr_post_share(self, conn):
        from app.persistence.stats import incr_post_share
        incr_post_share(conn, 'p1')
        post = conn.execute("SELECT share_count FROM posts WHERE post_id='p1'").fetchone()
        assert post[0] == 1

    def test_incr_follow_counts(self, conn):
        from app.persistence.stats import incr_follow_counts, decr_follow_counts
        conn.execute("INSERT INTO users(user_id,username,password) VALUES(2,'u2','pw')")
        conn.execute("INSERT INTO user_profile(user_id,nickname) VALUES(2,'U2')")
        incr_follow_counts(conn, 1, 2)
        p1 = conn.execute("SELECT follow_count FROM user_profile WHERE user_id=1").fetchone()
        p2 = conn.execute("SELECT fan_count FROM user_profile WHERE user_id=2").fetchone()
        assert p1[0] == 1
        assert p2[0] == 1
        decr_follow_counts(conn, 1, 2)
        p1 = conn.execute("SELECT follow_count FROM user_profile WHERE user_id=1").fetchone()
        assert p1[0] == 0

    def test_recalibrate_user_profile(self, conn):
        from app.persistence.stats import recalibrate_user_profile
        conn.execute("UPDATE user_profile SET like_num=99 WHERE user_id=1")
        recalibrate_user_profile(conn, 1)
        row = conn.execute("SELECT like_num FROM user_profile WHERE user_id=1").fetchone()
        assert row[0] == 0  # 实际帖子 like_count 是 0
