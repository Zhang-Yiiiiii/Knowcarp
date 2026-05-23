"""排行榜的共享类型与常量。

实际的计算流水线见 :mod:`app.reco.pipeline_llm`（LLM 打标 + 聚合），
持久化见 :mod:`app.persistence.snapshot_store`，HTTP 见
``app.api.endpoints.leaderboard``。本模块只放被多处复用的轻量类型。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Window = Literal["daily", "weekly", "monthly"]

# 各时间窗对应的回溯天数
WINDOW_TO_DAYS: dict[Window, int] = {"daily": 1, "weekly": 7, "monthly": 30}


@dataclass(frozen=True)
class LeaderboardEntry:
    """一条榜单条目。"""

    rank: int
    representative: str  # 展示标题
    count: int  # 同人去重后的热度计数
    sample_question: str  # 点击后填入聊天框的样例问题
