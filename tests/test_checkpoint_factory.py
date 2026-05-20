"""Tests for LangGraph checkpoint factory helpers."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.agent.runtime import CheckpointFactory
from app.config import Settings


def test_checkpoint_factory_builds_sqlite_saver(tmp_path, monkeypatch) -> None:
    """Build a SQLite-backed saver at the configured checkpoint path."""

    checkpoint_path = tmp_path / "state" / "langgraph_checkpoint.sqlite3"
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(checkpoint_path))

    config = Settings()
    saver = CheckpointFactory(config).build()

    assert checkpoint_path.exists()
    assert saver is not None
    assert hasattr(saver, "get_tuple")
