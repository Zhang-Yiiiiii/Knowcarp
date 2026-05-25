"""Tests for FastAPI application startup behavior."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import app.main as main_module


def test_app_startup_warms_up_knowledge_index(monkeypatch) -> None:
    """Lifespan startup should trigger one knowledge-index warmup."""

    warmup_calls: list[str] = []

    monkeypatch.setattr(
        main_module.index_service,
        "load_index",
        lambda: warmup_calls.append("loaded"),
    )
    monkeypatch.setattr(
        main_module,
        "_start_leaderboard_background_task",
        lambda: None,
    )

    with TestClient(main_module.create_app()):
        pass

    assert warmup_calls == ["loaded"]


def test_app_startup_keeps_service_available_when_warmup_fails(
    monkeypatch,
) -> None:
    """Warmup failures should not prevent the app from serving requests."""

    def _raise_load_error() -> None:
        raise RuntimeError("index missing")

    monkeypatch.setattr(main_module.index_service, "load_index", _raise_load_error)
    monkeypatch.setattr(
        main_module,
        "_start_leaderboard_background_task",
        lambda: None,
    )

    with TestClient(main_module.create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
