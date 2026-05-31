"""关注 Store 测试 — follow/unfollow/is_following/列表。"""
import pytest
import sqlite3
from pathlib import Path


@pytest.fixture
def conn():
    """创建临时数据库，包含 users/user_profile/user_follow 表。"""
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
        CREATE TABLE user_follow (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(user_id),
            follow_user_id INTEGER NOT NULL REFERENCES users(user_id),
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_follow_uid_fid ON user_follow(user_id, follow_user_id);
        CREATE INDEX IF NOT EXISTS idx_follow_fid ON user_follow(follow_user_id);

        INSERT INTO users(user_id,username,password) VALUES(1,'alice','pw');
        INSERT INTO users(user_id,username,password) VALUES(2,'bob','pw');
        INSERT INTO users(user_id,username,password) VALUES(3,'carol','pw');
        INSERT INTO user_profile(user_id,nickname) VALUES(1,'Alice');
        INSERT INTO user_profile(user_id,nickname) VALUES(2,'Bob');
        INSERT INTO user_profile(user_id,nickname) VALUES(3,'Carol');
    """)
    yield db
    db.close()


class TestFollowStore:
    def test_follow_creates_relationship(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        assert store.is_following(1, 2) is True
        assert store.is_following(2, 1) is False

    def test_unfollow_removes_relationship(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        store.unfollow(1, 2)
        assert store.is_following(1, 2) is False

    def test_cannot_follow_self(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        with pytest.raises(ValueError, match="follow yourself"):
            store.follow(1, 1)

    def test_duplicate_follow_is_idempotent(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        store.follow(1, 2)  # 不抛异常
        assert store.following_count(1) == 1

    def test_following_list(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        items = store.get_following(1)
        assert len(items) == 1
        assert items[0].user_id == 2

    def test_follower_list(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        items = store.get_followers(2)
        assert len(items) == 1
        assert items[0].user_id == 1

    def test_follow_updates_profile_counts(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        # 1 的关注数 +1
        row = conn.execute("SELECT follow_count FROM user_profile WHERE user_id=1").fetchone()
        assert row[0] == 1
        # 2 的粉丝数 +1
        row = conn.execute("SELECT fan_count FROM user_profile WHERE user_id=2").fetchone()
        assert row[0] == 1

    def test_following_count_and_follower_count(self, conn):
        from app.persistence.follow_store import FollowStore
        store = FollowStore(conn)
        store.follow(1, 2)
        store.follow(3, 2)
        assert store.following_count(1) == 1
        assert store.follower_count(2) == 2
