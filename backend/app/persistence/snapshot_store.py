"""排行榜快照持久化。

每个 window（daily/weekly/monthly）只保留最新一次的计算结果；endpoint
读取走 O(1) SELECT 查表，避免在用户请求线程上跑昂贵的 LLM pipeline。

Schema 字段冗余 ``prompt_version`` 与 ``source_message_count``，为未来：
- 缓存失效（prompt 变了 → 重算）
- 增量计算（按上次 source_message_count 的位置往后增量取）

留好扩展接口，MVP 只是写进去备用。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from sqlite3 import Connection, Row, connect

from app.config import Settings, settings
from app.reco.leaderboard import LeaderboardEntry


@dataclass(frozen=True)
class SavedSnapshot:
    """一次 leaderboard 计算结果的持久化形式。

    ``tag_keys`` 与 ``items`` 按位置一一对应，记录每个榜单条目对应的
    ``entity|event`` 标签，用于下次计算时做**标题粘性**（同一话题复用旧标题，
    避免因新增几条提问导致 LLM 重写出不同措辞而抖动）。
    """

    window: str
    computed_at: datetime
    prompt_version: str
    source_message_count: int
    data_source: str
    items: tuple[LeaderboardEntry, ...]
    tag_keys: tuple[str, ...] = ()


class SnapshotStore:
    """读写 ``leaderboard_snapshots`` 表。"""

    def __init__(self, config: Settings = settings) -> None:
        self._config = config
        self._schema_ready = False

    def save(self, snapshot: SavedSnapshot, *, tag_keys: list[str] | None = None) -> None:
        """写入或覆盖该 window 的快照。

        Args:
            snapshot: 快照内容。
            tag_keys: 与 items 一一对应的 ``entity|event`` 标签列表（标题粘性用）；
                None 时回退到 ``snapshot.tag_keys``。
        """

        self._ensure_schema()
        items_json = json.dumps(
            [
                {
                    "rank": item.rank,
                    "representative": item.representative,
                    "count": item.count,
                    "sample_question": item.sample_question,
                }
                for item in snapshot.items
            ],
            ensure_ascii=False,
        )
        effective_tag_keys = tag_keys if tag_keys is not None else list(snapshot.tag_keys)
        tag_keys_json = json.dumps(effective_tag_keys, ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO leaderboard_snapshots (
                    window, computed_at, prompt_version,
                    source_message_count, data_source, items_json, tag_keys_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(window) DO UPDATE SET
                    computed_at = excluded.computed_at,
                    prompt_version = excluded.prompt_version,
                    source_message_count = excluded.source_message_count,
                    data_source = excluded.data_source,
                    items_json = excluded.items_json,
                    tag_keys_json = excluded.tag_keys_json
                """,
                (
                    snapshot.window,
                    snapshot.computed_at.isoformat(),
                    snapshot.prompt_version,
                    snapshot.source_message_count,
                    snapshot.data_source,
                    items_json,
                    tag_keys_json,
                ),
            )

    def load(self, window: str) -> SavedSnapshot | None:
        """加载指定 window 的快照；不存在返回 None。"""

        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT window, computed_at, prompt_version,
                       source_message_count, data_source, items_json, tag_keys_json
                FROM leaderboard_snapshots
                WHERE window = ?
                """,
                (window,),
            ).fetchone()
        if row is None:
            return None
        items_raw = json.loads(row["items_json"])
        items = tuple(
            LeaderboardEntry(
                rank=item["rank"],
                representative=item["representative"],
                count=item["count"],
                sample_question=item["sample_question"],
            )
            for item in items_raw
        )
        tag_keys_raw = row["tag_keys_json"]
        tag_keys = tuple(json.loads(tag_keys_raw)) if tag_keys_raw else ()
        return SavedSnapshot(
            window=str(row["window"]),
            computed_at=datetime.fromisoformat(row["computed_at"]),
            prompt_version=str(row["prompt_version"]),
            source_message_count=int(row["source_message_count"]),
            data_source=str(row["data_source"]),
            items=items,
            tag_keys=tag_keys,
        )

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS leaderboard_snapshots (
                    window TEXT PRIMARY KEY,
                    computed_at TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    source_message_count INTEGER NOT NULL,
                    data_source TEXT NOT NULL,
                    items_json TEXT NOT NULL,
                    tag_keys_json TEXT NOT NULL DEFAULT '[]'
                );
                """
            )
        self._schema_ready = True

    def _connect(self) -> Connection:
        database_path = self._config.app_sqlite_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        conn = connect(database_path)
        conn.row_factory = Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn


snapshot_store = SnapshotStore()
