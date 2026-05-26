"""Tests for user profile endpoints."""

from pathlib import Path
import sys
import uuid

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _uname(tag: str = "") -> str:
    return f"up_{uuid.uuid4().hex[:8]}_{tag}"


@pytest.fixture
def c() -> TestClient:
    return TestClient(app)


class TestMyProfile:
    def test_get_my_profile(self, c: TestClient):
        u = _uname("p1")
        reg = c.post("/auth/register", json={"username": u, "password": "secret123", "display_name": "Profile One"})
        token = reg.json()["access_token"]
        res = c.get("/users/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        assert res.json()["username"] == u
        assert res.json()["display_name"] == "Profile One"

    def test_update_display_name(self, c: TestClient):
        u = _uname("p2")
        reg = c.post("/auth/register", json={"username": u, "password": "secret123"})
        token = reg.json()["access_token"]
        res = c.put("/users/me", json={"display_name": "Updated"}, headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        assert res.json()["display_name"] == "Updated"

    def test_update_empty_body_returns_400(self, c: TestClient):
        u = _uname("p3")
        reg = c.post("/auth/register", json={"username": u, "password": "secret123"})
        token = reg.json()["access_token"]
        res = c.put("/users/me", json={}, headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 400


class TestChangePassword:
    def test_change_password_succeeds(self, c: TestClient):
        u = _uname("pw")
        reg = c.post("/auth/register", json={"username": u, "password": "oldpassword"})
        token = reg.json()["access_token"]
        res = c.put("/users/me/password", json={"old_password": "oldpassword", "new_password": "newpassword"},
                    headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        login = c.post("/auth/login", json={"username": u, "password": "newpassword"})
        assert login.status_code == 200

    def test_change_password_wrong_old(self, c: TestClient):
        u = _uname("pw2")
        reg = c.post("/auth/register", json={"username": u, "password": "correct"})
        token = reg.json()["access_token"]
        res = c.put("/users/me/password", json={"old_password": "wrong", "new_password": "newpw123"},
                    headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 400
        assert "旧密码错误" in res.json()["detail"]

    def test_change_password_same_as_old(self, c: TestClient):
        u = _uname("pw3")
        reg = c.post("/auth/register", json={"username": u, "password": "samepw"})
        token = reg.json()["access_token"]
        res = c.put("/users/me/password", json={"old_password": "samepw", "new_password": "samepw"},
                    headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 400


class TestPublicProfile:
    def test_get_public_profile(self, c: TestClient):
        u = _uname("pub")
        reg = c.post("/auth/register", json={"username": u, "password": "secret123", "display_name": "Pub User"})
        uid = reg.json()["user"]["id"]
        res = c.get(f"/users/{uid}/public")
        assert res.status_code == 200
        assert res.json()["username"] == u
        assert "password" not in res.json()

    def test_public_profile_not_found(self, c: TestClient):
        res = c.get("/users/99999/public")
        assert res.status_code == 404
