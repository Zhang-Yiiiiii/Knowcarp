"""Tests for auth endpoints: register, login, me.

All tests use unique usernames with UUID suffix for repeatable runs.
"""

from pathlib import Path
import sys
import uuid

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _uname(tag: str = "") -> str:
    return f"t_{uuid.uuid4().hex[:8]}_{tag}"


@pytest.fixture
def c() -> TestClient:
    return TestClient(app)


class TestRegister:
    def test_register_creates_user_and_returns_token(self, c: TestClient):
        u = _uname("newuser")
        res = c.post("/auth/register", json={"username": u, "password": "secret123", "display_name": "New User"})
        assert res.status_code == 201
        body = res.json()
        assert "access_token" in body
        assert body["user"]["username"] == u
        assert body["user"]["display_name"] == "New User"
        assert body["user"]["role"] == "user"

    def test_register_duplicate_username_returns_409(self, c: TestClient):
        u = _uname("dup")
        c.post("/auth/register", json={"username": u, "password": "secret123"})
        res = c.post("/auth/register", json={"username": u, "password": "secret456"})
        assert res.status_code == 409
        assert "已被注册" in res.json()["detail"]

    def test_register_short_username_returns_422(self, c: TestClient):
        res = c.post("/auth/register", json={"username": "a", "password": "secret123"})
        assert res.status_code == 422


class TestLogin:
    def test_login_with_valid_credentials(self, c: TestClient):
        u = _uname("login")
        c.post("/auth/register", json={"username": u, "password": "pw123456"})
        res = c.post("/auth/login", json={"username": u, "password": "pw123456"})
        assert res.status_code == 200
        assert res.json()["user"]["username"] == u

    def test_login_wrong_password_returns_401(self, c: TestClient):
        u = _uname("wp")
        c.post("/auth/register", json={"username": u, "password": "correct"})
        res = c.post("/auth/login", json={"username": u, "password": "wrong"})
        assert res.status_code == 401

    def test_login_nonexistent_user_returns_401(self, c: TestClient):
        res = c.post("/auth/login", json={"username": _uname("nobody"), "password": "x"})
        assert res.status_code == 401
        assert "用户名或密码错误" in res.json()["detail"]


class TestMe:
    def test_me_returns_current_user(self, c: TestClient):
        u = _uname("me")
        reg = c.post("/auth/register", json={"username": u, "password": "pw123456", "display_name": "Me User"})
        token = reg.json()["access_token"]
        res = c.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        body = res.json()
        assert body["username"] == u
        assert body["display_name"] == "Me User"

    def test_me_without_token_returns_403(self, c: TestClient):
        res = c.get("/auth/me")
        assert res.status_code in (401, 403)

    def test_me_with_invalid_token_returns_401(self, c: TestClient):
        res = c.get("/auth/me", headers={"Authorization": "Bearer invalid.token.here"})
        assert res.status_code == 401


class TestRefresh:
    def test_refresh_returns_new_access_token(self, c: TestClient):
        from app.auth.jwt import create_refresh_token

        u = _uname("ref")
        reg = c.post("/auth/register", json={"username": u, "password": "pw123456"})
        uid = reg.json()["user"]["id"]
        refresh = create_refresh_token(uid)
        res = c.post("/auth/refresh", json={"refresh_token": refresh})
        assert res.status_code == 200
        assert "access_token" in res.json()

    def test_refresh_with_access_token_fails(self, c: TestClient):
        reg = c.post("/auth/register", json={"username": _uname("ref2"), "password": "pw123456"})
        access = reg.json()["access_token"]
        res = c.post("/auth/refresh", json={"refresh_token": access})
        assert res.status_code == 401

    def test_refresh_with_invalid_token_fails(self, c: TestClient):
        res = c.post("/auth/refresh", json={"refresh_token": "not.a.token"})
        assert res.status_code == 401


class TestAdminLoginFlow:
    """管理员登录两条路径的行为验证。"""

    def test_admin_can_login_via_auth_login(self, c: TestClient):
        """管理员应能通过 /auth/login 登录。"""
        u = _uname("admin_auth")
        # 通过 user_store 直接创建管理员用户（绕过注册的 role=user 默认值）
        from app.persistence.user_store import user_store
        user_store.create(u, "adminpass123", display_name="Admin User", role="admin")
        res = c.post("/auth/login", json={"username": u, "password": "adminpass123"})
        assert res.status_code == 200
        body = res.json()
        assert body["user"]["role"] == "admin"
        assert "refresh_token" in body

    def test_admin_login_rejects_regular_user(self, c: TestClient):
        """普通用户 POST /admin/login 应被拒绝。"""
        u = _uname("notadmin")
        c.post("/auth/register", json={"username": u, "password": "secret123"})
        res = c.post("/admin/login", json={"username": u, "password": "secret123"})
        assert res.status_code == 401
        assert "凭据错误" in res.json()["detail"]

    def test_admin_login_returns_full_response(self, c: TestClient):
        """管理员 POST /admin/login 应返回 user + refresh_token。"""
        u = _uname("admin_full")
        from app.persistence.user_store import user_store
        user_store.create(u, "adminpass123", display_name="Full Admin", role="admin")
        res = c.post("/admin/login", json={"username": u, "password": "adminpass123"})
        assert res.status_code == 200
        body = res.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert body["user"]["username"] == u
        assert body["user"]["role"] == "admin"
        assert body["user"]["display_name"] == "Full Admin"

    def test_login_returns_refresh_token(self, c: TestClient):
        """普通用户登录也应返回 refresh_token。"""
        u = _uname("rtok")
        c.post("/auth/register", json={"username": u, "password": "secret123"})
        res = c.post("/auth/login", json={"username": u, "password": "secret123"})
        assert res.status_code == 200
        body = res.json()
        assert "refresh_token" in body
        # verify it's a valid JWT with type=refresh
        from app.auth.jwt import decode_token
        payload = decode_token(body["refresh_token"])
        assert payload["type"] == "refresh"
