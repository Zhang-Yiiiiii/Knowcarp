"""Tests for LangGraph checkpoint factory helpers."""

import sqlite3
from pathlib import Path
import sys

from langgraph.checkpoint.base import empty_checkpoint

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


def test_checkpoint_factory_round_trips_checkpoint_metadata(
    tmp_path,
    monkeypatch,
) -> None:
    """Persist checkpoint metadata through the SqliteSaver compatibility shim."""

    checkpoint_path = tmp_path / "state" / "langgraph_checkpoint.sqlite3"
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(checkpoint_path))

    config = Settings(_env_file=None)
    saver = CheckpointFactory(config).build()
    checkpoint = empty_checkpoint()
    saved_config = saver.put(
        config={"configurable": {"thread_id": "thread-1", "checkpoint_ns": ""}},
        checkpoint=checkpoint,
        metadata={
            "source": "input",
            "step": -1,
            "parents": {"root": "checkpoint-0"},
            "counters_since_delta_snapshot": {"messages": (1, 2)},
        },
        new_versions={},
    )

    checkpoint_tuple = saver.get_tuple(saved_config)

    assert checkpoint_tuple is not None
    assert checkpoint_tuple.metadata["source"] == "input"
    assert checkpoint_tuple.metadata["step"] == -1
    assert checkpoint_tuple.metadata["parents"] == {"root": "checkpoint-0"}
    assert checkpoint_tuple.metadata["counters_since_delta_snapshot"] == {
        "messages": (1, 2)
    }


def test_checkpoint_factory_persists_metadata_without_pickle(
    tmp_path,
    monkeypatch,
) -> None:
    """Store checkpoint metadata in the safer JSON envelope format."""

    checkpoint_path = tmp_path / "state" / "langgraph_checkpoint.sqlite3"
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(checkpoint_path))

    config = Settings(_env_file=None)
    saver = CheckpointFactory(config).build()
    saver.put(
        config={"configurable": {"thread_id": "thread-2", "checkpoint_ns": ""}},
        checkpoint=empty_checkpoint(),
        metadata={"source": "input", "step": 1},
        new_versions={},
    )

    with sqlite3.connect(checkpoint_path) as connection:
        row = connection.execute(
            "SELECT metadata FROM checkpoints WHERE thread_id = ?",
            ("thread-2",),
        ).fetchone()

    assert row is not None
    assert bytes(row[0]).startswith(b"jsonplus:")
