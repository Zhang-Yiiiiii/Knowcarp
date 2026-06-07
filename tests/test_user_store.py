"""Tests for user_store and JWT module."""

import os
from pathlib import Path
import sys
import tempfile

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import pytest

from app.auth.jwt import create_access_token, create_refresh_token, decode_token
from app.persistence.user_store import UserRow, UserStore


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------


def test_create_and_decode_access_token():
    token = create_access_token(user_id=42, username="alice", role="user")
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["username"] == "alice"
    assert payload["role"] == "user"
    assert payload["type"] == "access"


def test_create_and_decode_admin_token():
    token = create_access_token(user_id=1, username="admin", role="admin")
    payload = decode_token(token)
    assert payload["role"] == "admin"


def test_create_and_decode_refresh_token():
    token = create_refresh_token(user_id=7)
    payload = decode_token(token)
    assert payload["sub"] == "7"
    assert payload["type"] == "refresh"


def test_decode_invalid_token_raises():
    with pytest.raises(Exception):
        decode_token("not.a.valid.token")


# ---------------------------------------------------------------------------
# UserStore (SQLite in a temp file)
# ---------------------------------------------------------------------------


@pytest.fixture
def store() -> UserStore:
    """Return a UserStore pointed at a temporary database."""
    s = UserStore()
    # Use a temp file inside the repo area to avoid Windows lock issues
    fd, path = tempfile.mkstemp(suffix=".sqlite3", dir=str(ROOT_DIR / "data" / "state"))
    os.close(fd)
    s._db_path = path
    yield s
    # Clean up temp files; SQLite WAL/journal may linger on Windows
    try:
        os.unlink(path)
    except PermissionError:
        pass  # Windows file lock — harmless
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            os.unlink(path + suffix)
        except (FileNotFoundError, PermissionError):
            pass


class TestCreateUser:
    def test_create_returns_user(self, store: UserStore):
        user = store.create("alice", "secret123", display_name="Alice")
        assert user.id == 1
        assert user.username == "alice"
        assert user.display_name == "Alice"
        assert user.role == "user"
        assert user.status == "active"

    def test_create_hashes_password(self, store: UserStore):
        user = store.create("bob", "p@ssw0rd")
        # stored password should be a bcrypt hash, not the plaintext
        assert user.password.startswith("$2")
        assert user.password != "p@ssw0rd"

    def test_create_duplicate_username_raises(self, store: UserStore):
        store.create("eve", "pw1")
        with pytest.raises(Exception):
            store.create("eve", "pw2")


class TestGetUser:
    def test_get_by_id_exists(self, store: UserStore):
        store.create("carol", "pw")
        user = store.get_by_id(1)
        assert user is not None
        assert user.username == "carol"

    def test_get_by_id_not_found(self, store: UserStore):
        assert store.get_by_id(9999) is None

    def test_get_by_username_exists(self, store: UserStore):
        store.create("dave", "pw")
        user = store.get_by_username("dave")
        assert user is not None
        assert user.id == 1

    def test_get_by_username_not_found(self, store: UserStore):
        assert store.get_by_username("nobody") is None


class TestUpdateUser:
    def test_update_display_name(self, store: UserStore):
        store.create("frank", "pw")
        ok = store.update(1, display_name="Frankie")
        assert ok is True
        assert store.get_by_id(1).display_name == "Frankie"

    def test_update_password(self, store: UserStore):
        store.create("grace", "old-pw")
        old_hash = store.get_by_id(1).password
        store.update(1, password="new-pw")
        new_hash = store.get_by_id(1).password
        assert new_hash != old_hash

    def test_update_nonexistent_returns_false(self, store: UserStore):
        assert store.update(9999, display_name="X") is False

    def test_update_ignores_unknown_fields(self, store: UserStore):
        store.create("heidi", "pw")
        ok = store.update(1, unknown="value")  # type: ignore[call-arg]
        assert ok is False  # no allowed columns changed


class TestListUsers:
    def test_list_empty(self, store: UserStore):
        items, total = store.list()
        assert total == 0
        assert items == []

    def test_list_pagination(self, store: UserStore):
        for i in range(5):
            store.create(f"user{i}", "pw")
        items, total = store.list(page=1, page_size=3)
        assert total == 5
        assert len(items) == 3

    def test_list_search(self, store: UserStore):
        store.create("alice", "pw", display_name="Alice Wang")
        store.create("bob", "pw", display_name="Bob Li")
        items, total = store.list(search="ali")
        assert total == 1
        assert items[0].username == "alice"

    def test_list_status_filter(self, store: UserStore):
        store.create("active1", "pw")
        store.create("disabled1", "pw")
        store.update(2, status="disabled")
        items, total = store.list(status="active")
        assert total == 1
        items2, total2 = store.list(status="disabled")
        assert total2 == 1


class TestDelete:
    def test_delete_soft_disables(self, store: UserStore):
        store.create("ivan", "pw")
        ok = store.delete(1)
        assert ok is True
        user = store.get_by_id(1)
        assert user.status == "disabled"


class TestEnsureAdmin:
    def test_creates_admin_when_missing(self, store: UserStore, monkeypatch):
        monkeypatch.setattr("app.persistence.user_store.settings.admin_username", "root")
        monkeypatch.setattr("app.persistence.user_store.settings.admin_password", "root123")
        store.ensure_admin()
        admin = store.get_by_username("root")
        assert admin is not None
        assert admin.role == "admin"
        assert admin.display_name == "管理员"

    def test_skips_when_password_empty(self, store: UserStore, monkeypatch):
        monkeypatch.setattr("app.persistence.user_store.settings.admin_username", "root")
        monkeypatch.setattr("app.persistence.user_store.settings.admin_password", "")
        store.ensure_admin()
        assert store.get_by_username("root") is None

    def test_does_not_reset_existing_admin_password(self, store: UserStore, monkeypatch):
        """ensure_admin 只在首次创建时设置密码，不会重置已有管理员的密码。"""
        monkeypatch.setattr("app.persistence.user_store.settings.admin_username", "root")
        monkeypatch.setattr("app.persistence.user_store.settings.admin_password", "old")
        store.ensure_admin()
        old_hash = store.get_by_username("root").password
        monkeypatch.setattr("app.persistence.user_store.settings.admin_password", "new")
        store.ensure_admin()
        new_hash = store.get_by_username("root").password
        assert new_hash == old_hash, "已有管理员的密码不应被重置"
