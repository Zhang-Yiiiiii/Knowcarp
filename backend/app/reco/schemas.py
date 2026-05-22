"""推荐系统算法层的内部数据结构。

这些是合成数据与算法流程使用的轻量数据类；对外 API 的请求/响应模型
按后端既有风格放在 app/models/schemas.py（见设计文档 §7.1）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

EventType = Literal["search", "read"]


@dataclass(frozen=True)
class Board:
    """一个校园板块（同时充当合成数据的主题）。"""

    board_id: str
    name: str
    keywords: tuple[str, ...]


@dataclass(frozen=True)
class Post:
    """一篇合成帖子。"""

    post_id: str
    board_id: str
    title: str
    content: str
    created_at: int  # 逻辑时刻（生成序号），越大越新


@dataclass(frozen=True)
class BehaviorEvent:
    """一条用户行为：搜索或阅读。"""

    user_id: str
    event_type: EventType
    target: str  # search 行为为 query 文本；read 行为为帖子 post_id
    board_id: str  # 该行为对应的板块（合成时的 ground-truth 标签）
    timestamp: int  # 该用户行为序列内的位置（从 0 起递增）


@dataclass(frozen=True)
class SyntheticUser:
    """一个合成用户，带 ground-truth 兴趣分布。"""

    user_id: str
    # board_id -> 兴趣概率；所有板块上的概率非负且和为 1
    interest_distribution: dict[str, float]


@dataclass(frozen=True)
class RecoDataset:
    """一份完整的合成推荐数据集，含训练/验证/测试三划分。"""

    boards: tuple[Board, ...]
    posts: tuple[Post, ...]
    users: tuple[SyntheticUser, ...]
    train_events: tuple[BehaviorEvent, ...]
    val_events: tuple[BehaviorEvent, ...]
    test_events: tuple[BehaviorEvent, ...]

    @property
    def all_events(self) -> tuple[BehaviorEvent, ...]:
        """返回三个划分合并后的全部行为。"""

        return self.train_events + self.val_events + self.test_events
