"""推荐流水线（P4，设计稿 §4.1 / §7）。

串起 多路召回 → 加权排序 → 重排过滤，对外提供 ``recommend(user_id)``。
通过 PostRepository / BehaviorRepository 解耦帖子后端（§7.2），因此测试与
离线评估都不依赖真实帖子模型。

多路召回融合：每路召回器按 key（同时作为信号名，如 ``vector`` / ``popularity``）
产出有序候选，候选在该路的名次转成信号分（越靠前越高）；再叠加 freshness，
经 WeightedScorer 加权排序，最后过滤已读 + 板块配额 + 截断 top_k。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.reco.ranking import ScoredCandidate, WeightedScorer
from app.reco.recall import BaseRecall
from app.reco.repository import BehaviorRepository, PostRepository
from app.reco.rerank import rerank

_DEFAULT_WEIGHTS = {"vector": 1.0, "popularity": 0.3, "freshness": 0.1}
_REASON_BY_SIGNAL = {
    "vector": "根据你的搜索与阅读兴趣推荐",
    "popularity": "近期热门",
    "freshness": "最新发布",
}


@dataclass
class RecoItem:
    """一条对外推荐结果。"""

    post_id: str
    title: str
    board: str
    reco_score: float
    reason: str


class RecommendationPipeline:
    """召回 → 排序 → 重排的端到端推荐流水线。"""

    def __init__(
        self,
        recallers: Mapping[str, BaseRecall],
        post_repo: PostRepository,
        behavior_repo: BehaviorRepository,
        *,
        weights: Mapping[str, float] | None = None,
        recall_top_n: int = 50,
        max_per_board: int | None = None,
    ) -> None:
        self._recallers = dict(recallers)
        self._post_repo = post_repo
        self._behavior_repo = behavior_repo
        self._weights = dict(weights) if weights else dict(_DEFAULT_WEIGHTS)
        self._scorer = WeightedScorer(self._weights)
        self._recall_top_n = recall_top_n
        self._max_per_board = max_per_board
        self._max_created_at = max(
            (post.created_at for post in post_repo.all_posts()), default=0
        )

    def recommend(
        self,
        user_id: str,
        top_k: int = 10,
        *,
        filter_consumed: bool = True,
    ) -> list[RecoItem]:
        """对用户产出 top_k 条推荐，可在本地调试时关闭已消费过滤。"""

        if top_k <= 0:
            return []
        candidates = self._collect_candidates(user_id)
        ranked = self._scorer.rank(candidates)
        read = self._behavior_repo.read_post_ids(user_id) if filter_consumed else set()
        final = rerank(
            ranked,
            exclude_post_ids=read,
            max_per_board=self._max_per_board,
            top_k=top_k,
        )
        return [self._to_item(candidate) for candidate in final]

    def _collect_candidates(self, user_id: str) -> list[ScoredCandidate]:
        signals_by_post: dict[str, dict[str, float]] = {}
        order: list[str] = []
        denom = max(self._recall_top_n, 1)

        for name, recaller in self._recallers.items():
            for rank, post_id in enumerate(recaller.recall(user_id, self._recall_top_n)):
                if post_id not in signals_by_post:
                    signals_by_post[post_id] = {}
                    order.append(post_id)
                signals_by_post[post_id][name] = 1.0 - rank / denom

        candidates: list[ScoredCandidate] = []
        for post_id in order:
            post = self._post_repo.get_post(post_id)
            if post is None:
                continue
            signals = dict(signals_by_post[post_id])
            signals["freshness"] = self._freshness(post.created_at)
            candidates.append(
                ScoredCandidate(
                    post_id=post_id,
                    board_id=post.board_id,
                    created_at=post.created_at,
                    signals=signals,
                )
            )
        return candidates

    def _freshness(self, created_at: int) -> float:
        if self._max_created_at <= 0:
            return 0.0
        return created_at / self._max_created_at

    def _to_item(self, candidate: ScoredCandidate) -> RecoItem:
        post = self._post_repo.get_post(candidate.post_id)
        return RecoItem(
            post_id=candidate.post_id,
            title=post.title if post else "",
            board=candidate.board_id,
            reco_score=round(candidate.score, 6),
            reason=self._reason(candidate),
        )

    def _reason(self, candidate: ScoredCandidate) -> str:
        contributions = {
            name: self._weights.get(name, 0.0) * value
            for name, value in candidate.signals.items()
        }
        if not contributions:
            return "为你推荐"
        top_signal = max(contributions, key=lambda name: contributions[name])
        return _REASON_BY_SIGNAL.get(top_signal, "为你推荐")
