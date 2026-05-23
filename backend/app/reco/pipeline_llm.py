"""LLM 驱动的排行榜计算流水线（背景任务真正干活的地方）。

把 sanitizer → PII 过滤 → 打标聚类 → 标题生成 → 快照持久化串成一条线。
不会在用户请求线程跑——endpoint 只读 ``snapshot_store``，pipeline 由
lifespan 后台任务定期调用。

埋伏笔：
- ``prompt_version``：把当前所有 LLM prompt 的版本拼成字符串写入快照，
  未来 prompt 改动后下次跑会带新 version，便于缓存层做 invalidate。
- 信号注入点：取消缓存装饰器、增量计算时，只要替换 ``compute`` 内部
  ``store.list_recent_user_messages`` 的实现即可。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.llm.llm_client import LLMClient
from app.persistence.conversation_store import ConversationStore
from app.persistence.snapshot_store import SavedSnapshot, SnapshotStore
from app.reco.aggregation import TaggedMessage, aggregate
from app.reco.leaderboard import (
    LeaderboardEntry,
    Window,
    WINDOW_TO_DAYS,
)
from app.reco.pii import judge_pii
from app.reco.sanitizer import sanitize
from app.reco.tag_cluster import TaggedCluster, normalize_against_vocab, tag_one
from app.reco.tag_vocabulary import TagVocabularyStore
from app.reco.title import generate_title

# 所有 LLM prompt 版本号拼一起；任意 prompt 升级时手动 +1
PROMPT_VERSION = "v1"

# 各 window 的时间衰减半衰期：取窗口跨度的一半，让"近半窗口"内的话题占优
_WINDOW_HALF_LIFE_HOURS: dict[str, float] = {
    "daily": 12.0,
    "weekly": 84.0,  # 3.5 天
    "monthly": 360.0,  # 15 天
}


@dataclass(frozen=True)
class PipelineMetrics:
    """单次 pipeline 跑完后的统计，便于日志/调试。"""

    window: str
    raw_count: int
    sanitized_count: int
    non_pii_count: int
    cluster_count: int
    items_count: int


class LeaderboardPipeline:
    """LLM 完整流水线：从 SQLite messages 到 leaderboard 快照。

    流程：拉取(带元数据) → sanitize → PII 过滤 → 逐条打标 →
    聚合(同人去重 + 时间衰减 + 动态阈值 + 排序) → 生成标题(带粘性) → 写快照。
    """

    def __init__(
        self,
        *,
        llm: LLMClient,
        conversation_store: ConversationStore,
        snapshot_store: SnapshotStore,
        vocabulary_store: "TagVocabularyStore | None" = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._llm = llm
        self._conv = conversation_store
        self._snap = snapshot_store
        self._vocab = vocabulary_store
        self._clock = clock

    def compute(self, *, window: Window, limit: int = 10) -> PipelineMetrics:
        """跑完整流水线并把结果写入快照表。返回统计 metrics。"""

        now = self._clock()
        since = now - timedelta(days=WINDOW_TO_DAYS[window])
        records = self._conv.list_recent_user_messages_detailed(since)

        # 1. sanitize：清洗 + 垃圾过滤（保留 user_id / 时间戳）
        sanitized: list[tuple[str, str | None, datetime]] = []
        for rec in records:
            r = sanitize(rec.content)
            if r.accepted:
                sanitized.append((r.cleaned, rec.user_id, rec.created_at))

        # 2 + 3. 对每条 unique cleaned 文本判 PII 并打标（去重 LLM 调用）
        # 词库挑选：把已知标签作为候选喂给 LLM，优先挑已有、没有才新建；
        # 新标签在**本批内**即时追加进候选，让同批后续问题也能挑到它，
        # 避免同一批里"图书馆几点关门"和"图书馆什么时候闭馆"被打成两个标签。
        known_pairs: list[tuple[str, str]] = (
            self._vocab.load_all() if self._vocab else []
        )
        # 保序去重：用 dict.fromkeys 而非 set，让本批内候选注入顺序稳定可复现
        unique_texts = list(dict.fromkeys(c for c, _, _ in sanitized))
        non_pii_count = 0
        tags: dict[str, tuple[str, str]] = {}
        for text in unique_texts:
            try:
                if judge_pii(text, self._llm).is_pii:
                    continue  # PII，丢弃
            except Exception:  # noqa: BLE001 — 失败保守视作 PII
                continue
            non_pii_count += 1
            try:
                if known_pairs:
                    raw = tag_one(text, self._llm, known_pairs=known_pairs)
                    entity, event = normalize_against_vocab(
                        raw.entity, raw.event, known_pairs
                    )
                else:
                    raw = tag_one(text, self._llm)
                    entity, event = raw.entity, raw.event
            except Exception:  # noqa: BLE001 — 打标失败跳过该条
                continue
            tags[text] = (entity, event)
            if self._vocab is not None:
                self._vocab.record(entity, event, now=now)
            if (entity, event) not in known_pairs:
                known_pairs.append((entity, event))  # 本批内即时可挑

        # 4. 组装带标签的消息（只保留通过 PII 且成功打标的）
        tagged_messages = [
            TaggedMessage(
                cleaned_text=cleaned,
                user_id=user_id,
                created_at=created_at,
                entity=tags[cleaned][0],
                event=tags[cleaned][1],
            )
            for cleaned, user_id, created_at in sanitized
            if cleaned in tags
        ]

        # 5. 聚合：同人去重 + 时间衰减 + 动态阈值 + 排序
        scored = aggregate(
            tagged_messages,
            now=now,
            half_life_hours=_WINDOW_HALF_LIFE_HOURS.get(window, 24.0),
        )

        # 6. 取 top-limit 生成标题（带粘性，复用上次快照的稳定标题）
        previous = self._snap.load(window)
        previous_titles = self._previous_title_map(previous)
        top = scored[:limit]
        items: list[LeaderboardEntry] = []
        for i, cluster in enumerate(top):
            tag_key = f"{cluster.entity}|{cluster.event}"
            title = previous_titles.get(tag_key)
            if title is None:
                # 复用 TaggedCluster 形态调标题生成器
                title = generate_title(
                    TaggedCluster(
                        entity=cluster.entity,
                        event=cluster.event,
                        member_texts=cluster.member_texts,
                        count=cluster.count,
                    ),
                    self._llm,
                )
            items.append(
                LeaderboardEntry(
                    rank=i + 1,
                    representative=title,
                    count=cluster.count,
                    sample_question=title,
                )
            )

        # 7. 写快照（tag_keys 存进 sample 便于下次粘性匹配，复用 items_json
        #    的 representative 即可——这里把 tag_key→title 落到一个并行结构）
        snapshot = SavedSnapshot(
            window=window,
            computed_at=now,
            prompt_version=PROMPT_VERSION,
            source_message_count=len(records),
            data_source="real" if items else "empty",
            items=tuple(items),
        )
        self._snap.save(snapshot, tag_keys=[f"{c.entity}|{c.event}" for c in top])

        return PipelineMetrics(
            window=window,
            raw_count=len(records),
            sanitized_count=len(sanitized),
            non_pii_count=non_pii_count,
            cluster_count=len(scored),
            items_count=len(items),
        )

    @staticmethod
    def _previous_title_map(previous) -> dict[str, str]:
        """从上次快照构造 ``tag_key -> title`` 映射，供标题粘性复用。

        快照存了并行的 ``tag_keys`` 列表与 ``items``，按位置一一对应。
        """

        if previous is None or not getattr(previous, "tag_keys", None):
            return {}
        mapping: dict[str, str] = {}
        for tag_key, item in zip(previous.tag_keys, previous.items):
            mapping[tag_key] = item.representative
        return mapping
