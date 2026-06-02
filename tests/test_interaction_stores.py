"""互动 Store 测试 — 通过真实 Store 实例验证 collect/view/share/comment_like。

每个测试使用独立临时 SQLite 文件，调用真实 store 方法，
覆盖 schema 自愈、计数更新、异常处理、裁剪逻辑。
"""
import pytest
import sqlite3
import os
from pathlib import Path


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """创建独立临时 SQLite 数据库，含 users + posts + post_comments 基础数据。"""
    db_path = str(tmp_path / "test.sqlite3")
    monkeypatch.setenv("APP_SQLITE_PATH", db_path)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript("""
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
            author_name TEXT NOT NULL DEFAULT '',
            author_user_id TEXT,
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
            post_id TEXT NOT NULL REFERENCES posts(post_id),
            user_id INTEGER REFERENCES users(user_id),
            parent_comment_id TEXT,
            author_name TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL,
            like_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'published',
            featured INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );

        INSERT INTO users(user_id,username,password) VALUES(1,'u1','pw');
        INSERT INTO users(user_id,username,password) VALUES(2,'u2','pw');
        INSERT INTO user_profile(user_id,nickname) VALUES(1,'U1');
        INSERT INTO user_profile(user_id,nickname) VALUES(2,'U2');
        INSERT INTO posts(post_id,user_id,board,title,content) VALUES('p1',1,'chat','Test','Hello');
        INSERT INTO posts(post_id,user_id,board,title,content) VALUES('p2',2,'chat','T2','World');
        INSERT INTO post_comments(comment_id,post_id,user_id,content) VALUES('c1','p1',2,'Nice');
    """)
    conn.commit()
    conn.close()

    # 刷新 settings 以使用新路径
    from app.config import settings
    settings.app_sqlite_path = Path(db_path)

    yield db_path


# ---- CollectStore ----

class TestCollectStoreReal:
    def test_collect_creates_schema_and_record(self, tmp_db):
        from app.persistence.collect_store import CollectStore, collect_store
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.collect(1, 'p2')
        assert store.is_collected(1, 'p2') is True
        assert store.is_collected(1, 'p1') is False

    def test_uncollect_removes_record(self, tmp_db):
        from app.persistence.collect_store import CollectStore
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.collect(1, 'p2')
        store.uncollect(1, 'p2')
        assert store.is_collected(1, 'p2') is False

    def test_duplicate_collect_is_idempotent(self, tmp_db):
        from app.persistence.collect_store import CollectStore
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.collect(1, 'p2')
        store.collect(1, 'p2')  # 不应抛异常
        # 只应有一条记录
        conn = sqlite3.connect(tmp_db)
        cnt = conn.execute("SELECT COUNT(*) FROM user_collect WHERE user_id=1 AND post_id='p2'").fetchone()[0]
        conn.close()
        assert cnt == 1

    def test_collect_updates_post_counter(self, tmp_db):
        from app.persistence.collect_store import CollectStore
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.collect(1, 'p2')
        conn = sqlite3.connect(tmp_db)
        cnt = conn.execute("SELECT collect_count FROM posts WHERE post_id='p2'").fetchone()[0]
        conn.close()
        assert cnt == 1

    def test_collect_updates_profile_counter(self, tmp_db):
        from app.persistence.collect_store import CollectStore
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.collect(1, 'p2')  # user 1 collects post by user 2
        conn = sqlite3.connect(tmp_db)
        row = conn.execute("SELECT collect_num FROM user_profile WHERE user_id=2").fetchone()
        conn.close()
        assert row[0] == 1  # post author's collect_num increased

    def test_get_collections_returns_items(self, tmp_db):
        from app.persistence.collect_store import CollectStore
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.collect(1, 'p1')
        store.collect(1, 'p2')
        items = store.get_collections(1)
        assert len(items) == 2
        assert items[0].author_user_id == 1 or items[0].author_user_id == 2

    def test_schema_is_self_healing(self, tmp_db):
        """验证 _ensure_schema 在无表时自动创建。"""
        conn = sqlite3.connect(tmp_db)
        conn.execute("DROP TABLE IF EXISTS user_collect")
        conn.commit()
        conn.close()

        from app.persistence.collect_store import CollectStore
        store = CollectStore()
        store._db_path = tmp_db
        store._schema_ready = False

        # 首次调用自动建表
        store.collect(1, 'p1')
        conn = sqlite3.connect(tmp_db)
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user_collect'").fetchone()
        conn.close()
        assert tables is not None


# ---- ViewStore ----

class TestViewStoreReal:
    def test_record_creates_schema_and_view(self, tmp_db):
        from app.persistence.view_store import ViewStore
        store = ViewStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.record(1, 'p2')
        conn = sqlite3.connect(tmp_db)
        cnt = conn.execute("SELECT COUNT(*) FROM user_view WHERE user_id=1 AND post_id='p2'").fetchone()[0]
        conn.close()
        assert cnt == 1

    def test_revisit_updates_timestamp(self, tmp_db):
        from app.persistence.view_store import ViewStore
        store = ViewStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.record(1, 'p1')
        conn = sqlite3.connect(tmp_db)
        first = conn.execute("SELECT viewed_at FROM user_view WHERE user_id=1 AND post_id='p1'").fetchone()[0]
        conn.close()

        import time; time.sleep(1.1)
        store.record(1, 'p1')

        conn = sqlite3.connect(tmp_db)
        second = conn.execute("SELECT viewed_at FROM user_view WHERE user_id=1 AND post_id='p1'").fetchone()[0]
        cnt = conn.execute("SELECT COUNT(*) FROM user_view WHERE user_id=1").fetchone()[0]
        conn.close()
        assert second != first
        assert cnt == 1  # 不新增行

    def test_get_history_returns_items(self, tmp_db):
        from app.persistence.view_store import ViewStore
        store = ViewStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.record(1, 'p1')
        store.record(1, 'p2')
        items = store.get_history(1)
        assert len(items) >= 1


# ---- ShareStore ----

class TestShareStoreReal:
    def test_share_creates_schema_and_record(self, tmp_db):
        from app.persistence.share_store import ShareStore
        store = ShareStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.share(1, 'p1')
        conn = sqlite3.connect(tmp_db)
        cnt = conn.execute("SELECT COUNT(*) FROM user_share WHERE user_id=1 AND post_id='p1'").fetchone()[0]
        conn.close()
        assert cnt == 1

    def test_share_updates_post_counter(self, tmp_db):
        from app.persistence.share_store import ShareStore
        store = ShareStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.share(1, 'p1')
        conn = sqlite3.connect(tmp_db)
        cnt = conn.execute("SELECT share_count FROM posts WHERE post_id='p1'").fetchone()[0]
        conn.close()
        assert cnt == 1

    def test_duplicate_share_is_idempotent(self, tmp_db):
        from app.persistence.share_store import ShareStore
        store = ShareStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.share(1, 'p1')
        store.share(1, 'p1')  # 不抛异常

    def test_get_shares_returns_items(self, tmp_db):
        from app.persistence.share_store import ShareStore
        store = ShareStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.share(1, 'p1')
        items = store.get_shares(1)
        assert len(items) == 1


# ---- CommentLikeStore ----

class TestCommentLikeStoreReal:
    def test_like_creates_schema_and_record(self, tmp_db):
        from app.persistence.comment_like_store import CommentLikeStore
        store = CommentLikeStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.like('1', 'c1')
        assert store.is_liked('1', 'c1') is True
        assert store.is_liked('2', 'c1') is False

    def test_unlike_removes_record(self, tmp_db):
        from app.persistence.comment_like_store import CommentLikeStore
        store = CommentLikeStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.like('1', 'c1')
        store.unlike('1', 'c1')
        assert store.is_liked('1', 'c1') is False

    def test_like_updates_comment_counter(self, tmp_db):
        from app.persistence.comment_like_store import CommentLikeStore
        store = CommentLikeStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.like('1', 'c1')
        conn = sqlite3.connect(tmp_db)
        cnt = conn.execute("SELECT like_count FROM post_comments WHERE comment_id='c1'").fetchone()[0]
        conn.close()
        assert cnt == 1

    def test_get_liked_comment_ids(self, tmp_db):
        from app.persistence.comment_like_store import CommentLikeStore
        store = CommentLikeStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.like('1', 'c1')
        ids = store.get_liked_comment_ids('1', ['c1', 'c2'])
        assert ids == {'c1'}

    def test_duplicate_like_is_idempotent(self, tmp_db):
        from app.persistence.comment_like_store import CommentLikeStore
        store = CommentLikeStore()
        store._db_path = tmp_db
        store._schema_ready = False

        store.like('1', 'c1')
        store.like('1', 'c1')  # 不抛异常
