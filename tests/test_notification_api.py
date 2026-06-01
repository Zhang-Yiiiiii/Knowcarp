"""通知 API 接口测试。"""

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(ROOT_DIR / "backend"))


def _fake_user():
    from app.persistence.user_store import UserRow
    return UserRow(
        id=1, username="test_user", password="",
        display_name="测试用户", email="", avatar="",
        role="user", bio="", status="active",
        created_at="2026-01-01T00:00:00", updated_at="2026-01-01T00:00:00",
    )


def _client(tmp_path: Path) -> TestClient:
    from app.main import app
    from app.api.dependencies import get_current_user
    from app.persistence.notification_store import notification_store

    sqlite_path = str(tmp_path / "knowcarp.sqlite3")
    # 创建临时 users 表（auth 依赖需要）
    _ensure_users_table(sqlite_path)

    # 将模块级 notification_store 单例切换到测试库
    notification_store._db_path = sqlite_path
    notification_store._schema_ready = False  # 强制重新建表

    # 注入 auth override
    app.dependency_overrides[get_current_user] = _fake_user
    return TestClient(app)


def _ensure_users_table(sqlite_path: str) -> None:
    from app.persistence.user_store import UserStore
    tmp_store = UserStore()
    tmp_store._db_path = sqlite_path
    tmp_store._ensure_schema()
    try:
        tmp_store.create(username="test_user", password="test", display_name="测试用户")
    except ValueError:
        pass


def test_unauthenticated_returns_401(tmp_path):
    """未认证请求返回 401 或 403。"""
    from app.main import app as bare_app
    bare_app.dependency_overrides.clear()
    client = TestClient(bare_app)
    res = client.get("/notifications")
    assert res.status_code in (401, 403)


def test_list_empty(tmp_path):
    client = _client(tmp_path)
    res = client.get("/notifications")
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert body["page"] == 1


def test_list_returns_notifications(tmp_path):
    from app.persistence.notification_store import notification_store
    client = _client(tmp_path)
    # 单例已在 _client 中指向测试库，直接使用
    notification_store.create(
        recipient_user_id=1, sender_user_id=2, type="like",
        post_id="post-1", title="张三 赞了你", content="test",
    )
    notification_store.create(
        recipient_user_id=1, sender_user_id=3, type="comment",
        post_id="post-1", title="李四 评论了", content="test",
    )

    res = client.get("/notifications")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 2


def test_list_filter_by_type(tmp_path):
    from app.persistence.notification_store import notification_store
    client = _client(tmp_path)
    notification_store._db_path = str(tmp_path / "knowcarp.sqlite3")
    notification_store.create(
        recipient_user_id=1, sender_user_id=2, type="like",
        post_id="p1", title="赞", content="t",
    )
    notification_store.create(
        recipient_user_id=1, sender_user_id=2, type="comment",
        post_id="p1", title="评论", content="t",
    )

    res = client.get("/notifications?type=like")
    items = res.json()["items"]
    assert len(items) == 1
    assert items[0]["type"] == "like"


def test_unread_count(tmp_path):
    from app.persistence.notification_store import notification_store
    client = _client(tmp_path)
    notification_store._db_path = str(tmp_path / "knowcarp.sqlite3")
    notification_store.create(
        recipient_user_id=1, sender_user_id=2, type="like",
        post_id="p1", title="赞", content="t",
    )

    res = client.get("/notifications/unread-count")
    assert res.json()["unread_count"] == 1


def test_mark_read(tmp_path):
    from app.persistence.notification_store import notification_store
    client = _client(tmp_path)
    notification_store._db_path = str(tmp_path / "knowcarp.sqlite3")
    nid = notification_store.create(
        recipient_user_id=1, sender_user_id=2, type="like",
        post_id="p1", title="赞", content="t",
    )

    res = client.post(f"/notifications/{nid}/read")
    assert res.json()["ok"] is True
    assert notification_store.get_unread_count(1) == 0


def test_mark_read_nonexistent_returns_404(tmp_path):
    client = _client(tmp_path)
    res = client.post("/notifications/99999/read")
    assert res.status_code == 404


def test_mark_all_read(tmp_path):
    from app.persistence.notification_store import notification_store
    client = _client(tmp_path)
    notification_store._db_path = str(tmp_path / "knowcarp.sqlite3")
    for i in range(3):
        notification_store.create(
            recipient_user_id=1, sender_user_id=2, type="like",
            post_id=f"p{i}", title=f"赞{i}", content="t",
        )

    res = client.post("/notifications/read-all")
    assert res.json()["ok"] is True
    assert notification_store.get_unread_count(1) == 0
