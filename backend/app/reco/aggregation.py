"""排行榜聚合与排序（Phase 2/3 的核心打分逻辑）。

把「已打好标签的去重消息」聚成簇并排序。集中处理：

- **同人去重**（Phase 2-1）：``(user_id, cleaned_text)`` 只计一次，
  防止一个人反复问刷榜。
- **时间衰减**（Phase 2-1）：簇的热度按其**最新活跃时间**指数衰减，
  让最近被问的话题排名更高（类似微博热搜的"实时性"）。
- **动态最小阈值**（Phase 2-3）：数据足够时只保留 ``count >= 2`` 的簇，
  滤掉只有一个人问过的噪声；数据太少时放宽到 1，避免空榜。
- **平局排序**（Phase 3-1）：score 相同按最新活跃时间、再按簇内最短成员文本
  长度，保证顺序确定可复现（榜单标题通常取自该最短成员）。

不调 LLM、不碰 DB——纯函数，便于穷举测试。
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TaggedMessage:
    """一条已清洗、已打标、带元数据的消息。"""

    cleaned_text: str
    user_id: str | None
    created_at: datetime
    entity: str
    event: str


@dataclass(frozen=True)
class ScoredCluster:
    """聚合并打分后的簇。"""

    entity: str
    event: str
    count: int  # 同人去重后的成员数（多少个不同的人-问题组合）
    score: float  # 时间衰减后的热度分（用于排序）
    latest_at: datetime  # 簇内最新一条消息时间
    member_texts: tuple[str, ...]  # 去重后的成员文本（保留首次出现序）


# 动态阈值：当去重后的总消息数达到该值，才启用「count>=2」过滤
MIN_TOTAL_FOR_THRESHOLD = 10


def dedupe_by_user(messages: list[TaggedMessage]) -> list[TaggedMessage]:
    """按 ``(user_id, cleaned_text)`` 去重，保留**最新**时间的那条。

    ``user_id`` 为 None（匿名）时，按 ``(None, cleaned_text)`` 去重——
    即所有匿名用户对同一问题合计只算一次。这是保守选择，宁可低估也不刷榜。
    """

    latest: dict[tuple[str | None, str], TaggedMessage] = {}
    for msg in messages:
        key = (msg.user_id, msg.cleaned_text)
        existing = latest.get(key)
        if existing is None or msg.created_at > existing.created_at:
            latest[key] = msg
    # 保持稳定顺序：按时间升序
    return sorted(latest.values(), key=lambda m: m.created_at)


def _decay_factor(age_seconds: float, half_life_seconds: float) -> float:
    """半衰期指数衰减：年龄达到 half_life 时衰减到 0.5。"""

    if half_life_seconds <= 0:
        return 1.0
    return math.pow(0.5, age_seconds / half_life_seconds)


def aggregate(
    messages: list[TaggedMessage],
    *,
    now: datetime,
    half_life_hours: float,
    min_count: int | None = None,
) -> list[ScoredCluster]:
    """对已打标消息做同人去重、聚类、时间衰减打分、阈值过滤、排序。

    Args:
        messages: 已清洗 + 已打标的消息（尚未去重）。
        now: 当前时间（注入便于测试）。
        half_life_hours: 时间衰减半衰期（小时）。簇热度按其最新活跃时间衰减。
        min_count: 显式最小 count 阈值；None 时按数据量动态决定
            （>= MIN_TOTAL_FOR_THRESHOLD 条则用 2，否则用 1）。

    Returns:
        ScoredCluster 列表，按 (score desc, latest_at desc, 最短成员文本短) 排序。
    """

    deduped = dedupe_by_user(messages)
    if not deduped:
        return []

    # 动态阈值
    if min_count is None:
        min_count = 2 if len(deduped) >= MIN_TOTAL_FOR_THRESHOLD else 1

    # 按 (entity, event) 分组
    groups: dict[tuple[str, str], list[TaggedMessage]] = defaultdict(list)
    for msg in deduped:
        groups[(msg.entity, msg.event)].append(msg)

    half_life_seconds = half_life_hours * 3600.0
    clusters: list[ScoredCluster] = []
    for (entity, event), members in groups.items():
        count = len(members)
        if count < min_count:
            continue
        latest_at = max(m.created_at for m in members)
        age_seconds = max(0.0, (now - latest_at).total_seconds())
        decay = _decay_factor(age_seconds, half_life_seconds)
        score = count * decay
        # member_texts 去重并保留首次出现序
        seen: dict[str, None] = {}
        for m in members:
            seen.setdefault(m.cleaned_text, None)
        clusters.append(
            ScoredCluster(
                entity=entity,
                event=event,
                count=count,
                score=score,
                latest_at=latest_at,
                member_texts=tuple(seen.keys()),
            )
        )

    # 排序：score 降序 → 最新活跃时间降序 → 簇内最短成员文本短优先
    # （榜单标题通常取自该最短成员，故以此作平局键，确定可复现）
    clusters.sort(
        key=lambda c: (
            -c.score,
            -c.latest_at.timestamp(),
            len(min(c.member_texts, key=len)) if c.member_texts else 0,
        )
    )
    return clusters
