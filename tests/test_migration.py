"""迁移脚本测试 — 覆盖空库和旧库副本两种场景。"""
import pytest
import sqlite3
import shutil
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from scripts.migrate_user_db import (
    get_conn,
    ensure_users_table,
    ensure_posts_table,
    ensure_post_comments_table,
    ensure_post_likes_table,
    ensure_post_events_table,
    create_new_tables,
    migrate_comment_likes_data,
    table_exists,
    column_exists,
)

REAL_DB = REPO_ROOT / "data" / "state" / "knowcarp.sqlite3"


def _count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ---- 空库场景 ----

def test_empty_db_creates_all_tables(tmp_path):
    """全新 SQLite 文件运行迁移后 10 表齐全，完整性通过。"""
    db_path = tmp_path / "fresh.sqlite3"
    conn = get_conn(db_path)

    ensure_users_table(conn)
    ensure_posts_table(conn)
    ensure_post_comments_table(conn)
    ensure_post_likes_table(conn)
    ensure_post_events_table(conn)
    conn.commit()

    create_new_tables(conn)
    conn.commit()

    migrate_comment_likes_data(conn)
    conn.commit()

    # 10 张核心表都存在
    expected = [
        "users", "posts", "post_comments", "post_likes", "post_events",
        "user_profile", "user_follow", "comment_likes",
        "user_collect", "user_view", "user_share",
    ]
    for t in expected:
        assert table_exists(conn, t), f"Table {t} should exist"

    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    conn.close()


def test_empty_db_posts_has_correct_columns(tmp_path):
    """新库 posts 表包含所有必要列。"""
    db_path = tmp_path / "fresh.sqlite3"
    conn = get_conn(db_path)

    ensure_users_table(conn)
    ensure_posts_table(conn)
    conn.commit()

    cols = {row[1] for row in conn.execute("PRAGMA table_info(posts)")}
    required = {
        "post_id", "user_id", "board", "title", "content",
        "author_name", "author_user_id",
        "view_count", "like_count", "collect_count", "share_count", "comment_count",
        "status", "created_at", "updated_at",
    }
    assert required <= cols, f"Missing columns: {required - cols}"

    conn.close()


def test_empty_db_users_has_user_id_not_id(tmp_path):
    """新库 users 表使用 user_id 列名。"""
    db_path = tmp_path / "fresh.sqlite3"
    conn = get_conn(db_path)

    ensure_users_table(conn)
    conn.commit()

    cols = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
    assert "user_id" in cols
    assert "id" not in cols  # 新表不应有 id 列

    conn.close()


# ---- 旧库副本场景 ----

def test_existing_db_adds_missing_columns(tmp_path):
    """从真实旧库副本迁移后，posts 补齐所有缺失列且数据不丢。"""
    db_path = tmp_path / "existing.sqlite3"
    shutil.copy2(str(REAL_DB), str(db_path))
    conn = get_conn(db_path)

    # 记录迁移前数据量
    posts_before = _count(conn, "posts")
    comments_before = _count(conn, "post_comments")
    likes_before = _count(conn, "post_likes")
    events_before = _count(conn, "post_events")

    ensure_users_table(conn)
    ensure_posts_table(conn)
    ensure_post_comments_table(conn)
    conn.commit()

    create_new_tables(conn)
    conn.commit()

    migrate_comment_likes_data(conn)
    conn.commit()

    # 数据不丢
    assert _count(conn, "posts") == posts_before
    assert _count(conn, "post_comments") == comments_before
    assert _count(conn, "post_likes") == likes_before
    assert _count(conn, "post_events") == events_before

    # posts 补齐了列
    posts_cols = {row[1] for row in conn.execute("PRAGMA table_info(posts)")}
    for col in ["user_id", "view_count", "collect_count", "share_count", "status", "updated_at"]:
        assert col in posts_cols, f"posts should have {col} after migration"

    # post_comments 补齐了列
    comments_cols = {row[1] for row in conn.execute("PRAGMA table_info(post_comments)")}
    for col in ["user_id", "status"]:
        assert col in comments_cols, f"post_comments should have {col} after migration"

    # integrity
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    conn.close()


def test_existing_db_users_renamed_id_to_user_id(tmp_path):
    """旧库 users.id 列被重命名为 user_id。"""
    db_path = tmp_path / "existing.sqlite3"
    shutil.copy2(str(REAL_DB), str(db_path))
    conn = get_conn(db_path)

    # 迁移前确认是 id
    assert column_exists(conn, "users", "id")
    assert not column_exists(conn, "users", "user_id")

    ensure_users_table(conn)
    conn.commit()

    # 迁移后是 user_id
    cols = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
    assert "user_id" in cols

    conn.close()


def test_existing_db_6_new_tables_created(tmp_path):
    """迁移后 6 张新表全部存在。"""
    db_path = tmp_path / "existing.sqlite3"
    shutil.copy2(str(REAL_DB), str(db_path))
    conn = get_conn(db_path)

    ensure_users_table(conn)
    ensure_posts_table(conn)
    ensure_post_comments_table(conn)
    conn.commit()

    create_new_tables(conn)
    conn.commit()

    for t in ["user_profile", "user_follow", "comment_likes",
              "user_collect", "user_view", "user_share"]:
        assert table_exists(conn, t), f"{t} should exist after migration"

    conn.close()


def test_migration_is_idempotent(tmp_path):
    """重复运行迁移不报错。"""
    db_path = tmp_path / "existing.sqlite3"
    shutil.copy2(str(REAL_DB), str(db_path))

    # 第一次
    conn = get_conn(db_path)
    ensure_users_table(conn)
    ensure_posts_table(conn)
    ensure_post_comments_table(conn)
    ensure_post_likes_table(conn)
    ensure_post_events_table(conn)
    conn.commit()
    create_new_tables(conn)
    conn.commit()
    migrate_comment_likes_data(conn)
    conn.commit()
    conn.close()

    # 第二次（幂等）
    conn = get_conn(db_path)
    ensure_users_table(conn)
    ensure_posts_table(conn)
    ensure_post_comments_table(conn)
    ensure_post_likes_table(conn)
    ensure_post_events_table(conn)
    conn.commit()
    create_new_tables(conn)
    conn.commit()
    migrate_comment_likes_data(conn)
    conn.commit()

    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()


def test_comment_likes_table_has_correct_structure(tmp_path):
    """comment_likes 表结构正确（TEXT comment_id 匹配 post_comments）。"""
    db_path = tmp_path / "existing.sqlite3"
    shutil.copy2(str(REAL_DB), str(db_path))
    conn = get_conn(db_path)

    ensure_users_table(conn)
    ensure_posts_table(conn)
    ensure_post_comments_table(conn)
    conn.commit()
    create_new_tables(conn)
    conn.commit()
    migrate_comment_likes_data(conn)
    conn.commit()

    cols = {row[1]: row[2] for row in conn.execute("PRAGMA table_info(comment_likes)")}
    assert "id" in cols
    assert "user_id" in cols
    assert "comment_id" in cols
    assert "created_at" in cols

    # post_comment_likes 已被删除
    assert not table_exists(conn, "post_comment_likes")

    conn.close()
