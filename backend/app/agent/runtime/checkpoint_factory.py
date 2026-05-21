"""Factories for LangGraph SQLite checkpointers."""

from __future__ import annotations

import base64
import json
import pickle
import sqlite3
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from app.config import Settings

_METADATA_PREFIX = b"jsonplus:"


class _MetadataSerializerCompat:
    """Serialize checkpoint metadata with a safe JSON envelope."""

    def dumps(self, obj: Any) -> bytes:
        """Serialize checkpoint metadata without relying on pickle storage."""

        envelope = _to_json_value(obj)
        return _METADATA_PREFIX + json.dumps(
            envelope,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")

    def loads(self, data: bytes | bytearray | memoryview | str) -> Any:
        """Deserialize checkpoint metadata produced by dumps."""

        raw = _coerce_bytes(data)
        if not raw.startswith(_METADATA_PREFIX):
            raise ValueError("Unsupported checkpoint metadata format.")

        envelope = json.loads(raw[len(_METADATA_PREFIX) :].decode("utf-8"))
        return _from_json_value(envelope)


def _coerce_bytes(data: bytes | bytearray | memoryview | str) -> bytes:
    """Normalize SQLite BLOB values into raw bytes."""

    if isinstance(data, memoryview):
        data = data.tobytes()
    if isinstance(data, str):
        data = data.encode("utf-8")
    return bytes(data)


def _migrate_legacy_metadata(
    connection: sqlite3.Connection,
    serializer: _MetadataSerializerCompat,
) -> None:
    """Rewrite legacy pickle metadata rows into the safer JSON format."""

    table_exists = connection.execute("""
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = 'checkpoints'
        """).fetchone()
    if table_exists is None:
        return

    rows = connection.execute(
        "SELECT rowid, metadata FROM checkpoints WHERE metadata IS NOT NULL"
    ).fetchall()
    updates: list[tuple[bytes, int]] = []

    for rowid, metadata in rows:
        raw = _coerce_bytes(metadata)
        if raw.startswith(_METADATA_PREFIX):
            continue

        # Legacy rows were written from trusted local runtime state via pickle.
        # Rewrite them once so future reads no longer depend on pickle storage.
        legacy_value = pickle.loads(raw)
        updates.append((serializer.dumps(legacy_value), int(rowid)))

    if updates:
        connection.executemany(
            "UPDATE checkpoints SET metadata = ? WHERE rowid = ?",
            updates,
        )
        connection.commit()


def _to_json_value(value: Any) -> Any:
    """Convert checkpoint metadata into a JSON-serializable structure."""

    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, tuple):
        return {
            "__knowcarp_type__": "tuple",
            "items": [_to_json_value(item) for item in value],
        }
    if isinstance(value, list):
        return [_to_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {
            "__knowcarp_type__": "bytes",
            "data": base64.b64encode(_coerce_bytes(value)).decode("ascii"),
        }
    raise TypeError(f"Unsupported checkpoint metadata type: {type(value)!r}")


def _from_json_value(value: Any) -> Any:
    """Restore checkpoint metadata from the JSON envelope."""

    if isinstance(value, list):
        return [_from_json_value(item) for item in value]
    if not isinstance(value, dict):
        return value

    marker = value.get("__knowcarp_type__")
    if marker == "tuple":
        return tuple(_from_json_value(item) for item in value.get("items", []))
    if marker == "bytes":
        return base64.b64decode(str(value.get("data", "")))

    return {str(key): _from_json_value(item) for key, item in value.items()}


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
        metadata_serializer = _MetadataSerializerCompat()
        _migrate_legacy_metadata(connection, metadata_serializer)
        saver.jsonplus_serde = metadata_serializer
        return saver
