"""Tests for admin user management endpoints."""

from pathlib import Path
import sys
import uuid

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt import create_access_token
from app.main import app
from app.persistence.user_store import user_store


def _uname(tag: str = "") -> str:
    return f"au_{uuid.uuid4().hex[:8]}_{tag}"


def _admin_auth() -> dict:
    user_store.ensure_admin()
    admin = user_store.get_by_username("admin")
    token = create_access_token(admin.id, admin.username, "admin")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def c() -> TestClient:
    return TestClient(app)


@pytest.fixture
def admin(c: TestClient) -> dict:
    return _admin_auth()


class TestListUsers:
    def test_admin_can_list_users(self, c: TestClient, admin: dict):
        c.post("/auth/register", json={"username": _uname("l1"), "password": "pw123456"})
        c.post("/auth/register", json={"username": _uname("l2"), "password": "pw123456"})
        res = c.get("/admin/users", headers=admin)
        assert res.status_code == 200
        body = res.json()
        assert body["total"] >= 2

    def test_non_admin_cannot_list_users(self, c: TestClient):
        u = _uname("reg")
        reg = c.post("/auth/register", json={"username": u, "password": "pw123456"})
        token = reg.json()["access_token"]
        res = c.get("/admin/users", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 403

    def test_list_users_supports_search(self, c: TestClient, admin: dict):
        u = _uname("search")
        c.post("/auth/register", json={"username": u, "password": "pw123456", "display_name": "FindMe"})
        res = c.get("/admin/users?search=FindMe", headers=admin)
        assert res.status_code == 200
        assert res.json()["total"] >= 1


class TestGetUser:
    def test_admin_can_get_user_detail(self, c: TestClient, admin: dict):
        u = _uname("det")
        reg = c.post("/auth/register", json={"username": u, "password": "pw123456"})
        uid = reg.json()["user"]["id"]
        res = c.get(f"/admin/users/{uid}", headers=admin)
        assert res.status_code == 200
        assert res.json()["username"] == u

    def test_get_nonexistent_user_returns_404(self, c: TestClient, admin: dict):
        res = c.get("/admin/users/99999", headers=admin)
        assert res.status_code == 404


class TestUpdateUser:
    def test_admin_can_update_user_role(self, c: TestClient, admin: dict):
        u = _uname("role")
        reg = c.post("/auth/register", json={"username": u, "password": "pw123456"})
        uid = reg.json()["user"]["id"]
        res = c.put(f"/admin/users/{uid}", json={"role": "admin"}, headers=admin)
        assert res.status_code == 200
        assert res.json()["role"] == "admin"

    def test_admin_cannot_disable_self(self, c: TestClient, admin: dict):
        me = c.get("/auth/me", headers=admin)
        admin_id = me.json()["id"]
        res = c.put(f"/admin/users/{admin_id}", json={"status": "disabled"}, headers=admin)
        assert res.status_code == 400
        assert "不能禁用自己" in res.json()["detail"]


class TestDisableUser:
    def test_admin_can_disable_user(self, c: TestClient, admin: dict):
        u = _uname("dis")
        reg = c.post("/auth/register", json={"username": u, "password": "pw123456"})
        uid = reg.json()["user"]["id"]
        res = c.delete(f"/admin/users/{uid}", headers=admin)
        assert res.status_code == 200
        login = c.post("/auth/login", json={"username": u, "password": "pw123456"})
        assert login.status_code == 403

    def test_disable_nonexistent_user_returns_404(self, c: TestClient, admin: dict):
        res = c.delete("/admin/users/99999", headers=admin)
        assert res.status_code == 404
