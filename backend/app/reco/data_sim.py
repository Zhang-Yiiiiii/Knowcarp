"""合成校园推荐数据生成器。

在没有真实用户行为数据的阶段，用一个固定随机种子、可复现的模拟器，
产出带 ground-truth 兴趣分布的数据集，用于离线跑通并评估推荐算法。
设计见 docs/recommendation-design.md §5.1。
"""

from __future__ import annotations

import random

from app.reco.schemas import (
    BehaviorEvent,
    Board,
    Post,
    RecoDataset,
    SyntheticUser,
)

# 7 个校园板块及其关键词表（合成数据的主题骨架，见设计文档 §5.1 / §10）。
DEFAULT_BOARDS: tuple[Board, ...] = (
    Board(
        "course",
        "选课考务",
        ("选课", "退课", "补选", "考试安排", "成绩查询", "学分", "重修", "教务系统"),
    ),
    Board(
        "dining",
        "食堂餐饮",
        ("食堂", "饭卡", "窗口", "菜价", "营业时间", "外卖", "清真餐厅"),
    ),
    Board(
        "dorm",
        "宿舍后勤",
        ("宿舍", "床位", "空调", "报修", "热水", "宿管", "断电"),
    ),
    Board(
        "library",
        "图书馆",
        ("图书馆", "借书", "自习室", "还书", "续借", "座位预约", "开放时间"),
    ),
    Board(
        "club",
        "社团活动",
        ("社团", "纳新", "活动", "报名", "社联", "文艺", "比赛"),
    ),
    Board(
        "career",
        "就业实习",
        ("招聘", "实习", "简历", "宣讲会", "offer", "求职", "双选会"),
    ),
    Board(
        "transport",
        "校园出行",
        ("校车", "班车", "共享单车", "停车", "地铁", "校门", "出入"),
    ),
)

_QUERY_TEMPLATES = (
    "{a}{b}怎么办",
    "{a}在哪里",
    "{a}{b}是什么时候",
    "如何{a}",
    "{a}相关问题",
)
_TITLE_TEMPLATES = (
    "关于{a}的{b}",
    "{a}{b}经验分享",
    "{a}攻略",
    "请问{a}{b}",
)


class SyntheticDataGenerator:
    """生成可复现的合成校园推荐数据集。"""

    def __init__(
        self,
        seed: int = 42,
        n_users: int = 30,
        n_posts_per_board: int = 8,
        n_events_per_user: int = 20,
        boards: tuple[Board, ...] = DEFAULT_BOARDS,
        train_ratio: float = 0.6,
        val_ratio: float = 0.2,
    ) -> None:
        """记录生成参数。

        Args:
            seed: 随机种子；固定后 generate() 完全可复现。
            n_users: 合成用户数。
            n_posts_per_board: 每个板块生成的帖子数。
            n_events_per_user: 每个用户生成的行为数。
            boards: 板块定义；默认使用 DEFAULT_BOARDS。
            train_ratio: 训练集占每个用户行为序列的比例。
            val_ratio: 验证集比例；其余归测试集。
        """

        self._seed = seed
        self._n_users = n_users
        self._n_posts_per_board = n_posts_per_board
        self._n_events_per_user = n_events_per_user
        self._boards = tuple(boards)
        self._train_ratio = train_ratio
        self._val_ratio = val_ratio
        self._board_index = {board.board_id: board for board in self._boards}

    def generate(self) -> RecoDataset:
        """生成一份完整的、含三划分的合成数据集。"""

        rng = random.Random(self._seed)
        posts = self._generate_posts(rng)
        users = self._generate_users(rng)
        posts_by_board = self._group_posts_by_board(posts)
        train, val, test = self._generate_and_split_events(rng, users, posts_by_board)
        return RecoDataset(
            boards=self._boards,
            posts=tuple(posts),
            users=tuple(users),
            train_events=tuple(train),
            val_events=tuple(val),
            test_events=tuple(test),
        )

    def _generate_posts(self, rng: random.Random) -> list[Post]:
        """为每个板块生成若干帖子，文本由该板块关键词组合而成。"""

        posts: list[Post] = []
        created_at = 0
        for board in self._boards:
            for index in range(self._n_posts_per_board):
                first, second = self._two_keywords(rng, board)
                title = rng.choice(_TITLE_TEMPLATES).format(a=first, b=second)
                content = f"{first}、{second}相关：关于{board.name}的帖子内容。"
                posts.append(
                    Post(
                        post_id=f"post-{board.board_id}-{index}",
                        board_id=board.board_id,
                        title=title,
                        content=content,
                        created_at=created_at,
                    )
                )
                created_at += 1
        return posts

    def _generate_users(self, rng: random.Random) -> list[SyntheticUser]:
        """生成带 ground-truth 兴趣分布的合成用户。"""

        users: list[SyntheticUser] = []
        for index in range(self._n_users):
            users.append(
                SyntheticUser(
                    user_id=f"user-{index:03d}",
                    interest_distribution=self._sample_interest(rng),
                )
            )
        return users

    def _sample_interest(self, rng: random.Random) -> dict[str, float]:
        """采样一个归一化的兴趣分布。

        权重取立方使分布偏斜：多数板块兴趣低、少数板块兴趣高，
        以此模拟用户的"主导兴趣"。
        """

        weights = [rng.random() ** 3 for _ in self._boards]
        total = sum(weights)
        if total == 0.0:
            uniform = 1.0 / len(self._boards)
            return {board.board_id: uniform for board in self._boards}
        return {
            board.board_id: weight / total
            for board, weight in zip(self._boards, weights)
        }

    def _generate_and_split_events(
        self,
        rng: random.Random,
        users: list[SyntheticUser],
        posts_by_board: dict[str, list[Post]],
    ) -> tuple[list[BehaviorEvent], list[BehaviorEvent], list[BehaviorEvent]]:
        """为每个用户按兴趣分布生成行为，并按时序切成 train/val/test。"""

        train: list[BehaviorEvent] = []
        val: list[BehaviorEvent] = []
        test: list[BehaviorEvent] = []
        board_ids = [board.board_id for board in self._boards]

        for user in users:
            weights = [user.interest_distribution[bid] for bid in board_ids]
            events: list[BehaviorEvent] = []
            for step in range(self._n_events_per_user):
                board_id = rng.choices(board_ids, weights=weights, k=1)[0]
                board = self._board_index[board_id]
                if rng.random() < 0.5:
                    first, second = self._two_keywords(rng, board)
                    event_type = "search"
                    target = rng.choice(_QUERY_TEMPLATES).format(a=first, b=second)
                else:
                    event_type = "read"
                    target = rng.choice(posts_by_board[board_id]).post_id
                events.append(
                    BehaviorEvent(
                        user_id=user.user_id,
                        event_type=event_type,
                        target=target,
                        board_id=board_id,
                        timestamp=step,
                    )
                )
            user_train, user_val, user_test = self._split_one_user(events)
            train.extend(user_train)
            val.extend(user_val)
            test.extend(user_test)

        return train, val, test

    def _split_one_user(
        self,
        events: list[BehaviorEvent],
    ) -> tuple[list[BehaviorEvent], list[BehaviorEvent], list[BehaviorEvent]]:
        """把一个用户的行为序列按时序切成 train/val/test 三段。"""

        count = len(events)
        n_train = int(count * self._train_ratio)
        n_val = int(count * self._val_ratio)
        return (
            events[:n_train],
            events[n_train : n_train + n_val],
            events[n_train + n_val :],
        )

    def _two_keywords(self, rng: random.Random, board: Board) -> tuple[str, str]:
        """从板块关键词表里取两个词（不足两个时退化为重复同一个词）。"""

        if len(board.keywords) >= 2:
            first, second = rng.sample(board.keywords, 2)
            return first, second
        only = board.keywords[0]
        return only, only

    def _group_posts_by_board(self, posts: list[Post]) -> dict[str, list[Post]]:
        """把帖子按板块分组，便于按板块采样阅读目标。"""

        grouped: dict[str, list[Post]] = {}
        for post in posts:
            grouped.setdefault(post.board_id, []).append(post)
        return grouped
