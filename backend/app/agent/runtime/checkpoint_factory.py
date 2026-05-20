"""Factories for LangGraph SQLite checkpointers."""

from __future__ import annotations

import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver

from app.config import Settings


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
        return SqliteSaver(connection)
