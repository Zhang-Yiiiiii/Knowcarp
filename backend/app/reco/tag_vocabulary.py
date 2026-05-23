"""动态标签库：从对话里自然生长的 (entity, event) 标签集合。

排行榜打标不再让 LLM 自由生成标签（temperature=1 下同义会分裂成
"关门时间 / 闭馆"），而是把**已知标签**作为候选喂给 LLM，优先挑已有、
没有才新建，新建的写回库。这样：

- 常见话题第一次新建后即固定，后续命中已有标签 → 打标稳定；
- 突发新事件（如"免费领甘蔗"）第一次新建即可进库，不会被漏掉；
- 词库随对话自然演化，零人工维护。

种子词库（``SEED_PAIRS``）在表为空时注入一次，给冷启动一个稳定起点。
``record`` 维护 ``hit_count`` / ``last_seen`` 为未来的频次淘汰留接口
（``prune`` 暂不实现淘汰逻辑）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from sqlite3 import Connection, Row, connect

from app.config import Settings, settings

# 种子词库：(entity, event) 对。给冷启动一个稳定起点；之后随对话生长。
# 复用推荐系统已有的校园板块划分，并补充常见实体。
SEED_PAIRS: tuple[tuple[str, str], ...] = (
    ("图书馆", "关门时间"),
    ("图书馆", "开门时间"),
    ("图书馆", "借书"),
    ("图书馆", "自习室"),
    ("食堂", "关门时间"),
    ("食堂", "营业时间"),
    ("食堂", "菜价"),
    ("宿舍", "报修"),
    ("宿舍", "热水"),
    ("宿舍", "门禁"),
    ("校园卡", "充值"),
    ("校园卡", "挂失"),
    ("校园卡", "余额"),
    ("校车", "班次"),
    ("校车", "路线"),
    ("教务系统", "选课"),
    ("教务系统", "成绩查询"),
    ("教务系统", "考试安排"),
    ("社团活动", "纳新"),
    ("社团活动", "报名"),
    ("就业实习", "招聘"),
    ("就业实习", "宣讲会"),
    ("教学楼", "开放时间"),
    ("快递", "取件"),
    ("医务室", "挂号"),
    ("网络", "报修"),
)


@dataclass(frozen=True)
class VocabEntry:
    """词库里的一条标签及其统计。"""

    entity: str
    event: str
    hit_count: int


class TagVocabularyStore:
    """读写 ``tag_vocabulary`` 表；首次访问时注入种子。"""

    def __init__(self, config: Settings = settings) -> None:
        self._config = config
        self._schema_ready = False

    def load_all(self) -> list[tuple[str, str]]:
        """返回所有已知 (entity, event) 对，按 hit_count 降序（高频在前）。"""

        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT entity, event FROM tag_vocabulary "
                "ORDER BY hit_count DESC, rowid ASC"
            ).fetchall()
        return [(str(r["entity"]), str(r["event"])) for r in rows]

    def known_entities(self) -> list[str]:
        """返回去重后的已知 entity 列表，保持 hit_count 顺序。"""

        seen: dict[str, None] = {}
        for entity, _ in self.load_all():
            seen.setdefault(entity, None)
        return list(seen.keys())

    def record(self, entity: str, event: str, *, now: datetime) -> None:
        """记录一次标签命中：已有则 hit_count+1，否则新建。"""

        self._ensure_schema()
        iso = now.isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO tag_vocabulary (entity, event, hit_count, first_seen, last_seen)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(entity, event) DO UPDATE SET
                    hit_count = hit_count + 1,
                    last_seen = excluded.last_seen
                """,
                (entity, event, iso, iso),
            )

    def prune(self, *, before: datetime) -> int:
        """淘汰接口（未来用）：删除 last_seen 早于 before 的标签。

        MVP 暂不在 pipeline 中调用——词库膨胀到需要清理时再启用。
        返回删除条数。
        """

        self._ensure_schema()
        with self._connect() as connection:
            cur = connection.execute(
                "DELETE FROM tag_vocabulary WHERE last_seen < ?",
                (before.isoformat(),),
            )
            return cur.rowcount

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS tag_vocabulary (
                    entity TEXT NOT NULL,
                    event TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    PRIMARY KEY (entity, event)
                );
                """
            )
            # 表为空时注入种子（只在真正第一次发生）
            row = connection.execute(
                "SELECT COUNT(*) AS n FROM tag_vocabulary"
            ).fetchone()
            if int(row["n"]) == 0:
                seed_iso = "1970-01-01T00:00:00+00:00"  # 种子标记为最早，便于区分
                connection.executemany(
                    """
                    INSERT OR IGNORE INTO tag_vocabulary
                        (entity, event, hit_count, first_seen, last_seen)
                    VALUES (?, ?, 0, ?, ?)
                    """,
                    [(e, v, seed_iso, seed_iso) for e, v in SEED_PAIRS],
                )
        self._schema_ready = True

    def _connect(self) -> Connection:
        database_path = self._config.app_sqlite_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        conn = connect(database_path)
        conn.row_factory = Row
        return conn


tag_vocabulary_store = TagVocabularyStore()
