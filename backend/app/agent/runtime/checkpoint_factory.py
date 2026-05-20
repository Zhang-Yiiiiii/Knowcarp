"""Factories for LangGraph SQLite checkpointers."""

from __future__ import annotations

import pickle
import sqlite3
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from app.config import Settings


class _MetadataSerializerCompat:
    """Adapt JsonPlusSerializer to the untyped metadata API used by SqliteSaver."""

    def dumps(self, obj: Any) -> bytes:
        """Serialize checkpoint metadata without losing Python value types."""

        return pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)

    def loads(self, data: bytes | bytearray | memoryview | str) -> Any:
        """Deserialize checkpoint metadata produced by dumps."""

        if isinstance(data, memoryview):
            data = data.tobytes()
        if isinstance(data, str):
            data = data.encode("utf-8")
        return pickle.loads(bytes(data))


class CheckpointFactory:
    """Build LangGraph checkpoint savers for the application."""

    def __init__(self, config: Settings) -> None:
        """Store runtime settings needed by the checkpoint saver.

        Args:
            config: Runtime settings loaded from environment variables.
        """

        self._config = config

    def build(self) -> SqliteSaver:
        """Create a SQLite-backed LangGraph checkpoint saver.

        Returns:
            A checkpoint saver backed by the configured SQLite database.
        """

        checkpoint_path = self._config.checkpoint_sqlite_path
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(
            checkpoint_path,
            check_same_thread=False,
        )
        saver = SqliteSaver(connection)
        saver.jsonplus_serde = _MetadataSerializerCompat()
        return saver
