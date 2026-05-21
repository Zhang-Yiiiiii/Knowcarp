"""推荐侧仓储抽象（设计稿 §7.2）。

PostRepository / BehaviorRepository 把算法核心与帖子后端解耦：测试与离线
评估注入合成数据实现；将来帖子板块后端就位后，补一个真实实现即可，
算法侧与流水线无需改动。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict

from app.reco.schemas import Post, RecoDataset


class PostRepository(ABC):
    """帖子元信息访问接口。"""

    @abstractmethod
    def get_post(self, post_id: str) -> Post | None:
        """按 id 取帖子；不存在返回 None。"""

    @abstractmethod
    def all_posts(self) -> list[Post]:
        """返回全部帖子。"""


class BehaviorRepository(ABC):
    """用户行为访问接口。"""

    @abstractmethod
    def read_post_ids(self, user_id: str) -> set[str]:
        """返回该用户已读的帖子集合（推荐时用于过滤已读）。"""


class InMemoryPostRepository(PostRepository):
    """基于内存帖子列表的实现（合成数据 / 测试用）。"""

    def __init__(self, posts) -> None:
        self._all = list(posts)
        self._by_id = {post.post_id: post for post in self._all}

    def get_post(self, post_id: str) -> Post | None:
        return self._by_id.get(post_id)

    def all_posts(self) -> list[Post]:
        return list(self._all)


class DatasetBehaviorRepository(BehaviorRepository):
    """从合成数据集的 train read 行为统计用户已读（合成数据 / 测试用）。"""

    def __init__(self, dataset: RecoDataset) -> None:
        read: dict[str, set[str]] = defaultdict(set)
        for event in dataset.train_events:
            if event.event_type == "read":
                read[event.user_id].add(event.target)
        self._read = read

    def read_post_ids(self, user_id: str) -> set[str]:
        return set(self._read.get(user_id, set()))
