"""排序层：多信号加权打分（设计稿 §4.4）。

v1 用可解释的线性加权：``final = Σ w_i · signal_i``。
权重应在 validation 集上调（不能用 test，防数据泄漏）；v2（可选）再上
LR/GBDT 学点击率。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace


@dataclass
class ScoredCandidate:
    """一个待排序的候选帖子及其各路信号分与最终得分。"""

    post_id: str
    board_id: str
    created_at: int = 0
    # 各路信号：如 vector_sim / popularity / freshness / board_affinity / collab
    signals: dict[str, float] = field(default_factory=dict)
    score: float = 0.0


class WeightedScorer:
    """对候选按信号的线性加权打分并排序。"""

    def __init__(self, weights: Mapping[str, float]) -> None:
        """记录各信号权重；未配置权重的信号按 0 处理。"""

        self._weights = dict(weights)

    def score_one(self, candidate: ScoredCandidate) -> float:
        """计算单个候选的加权总分。"""

        return sum(
            self._weights.get(name, 0.0) * value
            for name, value in candidate.signals.items()
        )

    def rank(self, candidates: Iterable[ScoredCandidate]) -> list[ScoredCandidate]:
        """给每个候选写入 score 并按 (score 降序, post_id 升序) 排序。"""

        scored = [replace(c, score=self.score_one(c)) for c in candidates]
        scored.sort(key=lambda c: (-c.score, c.post_id))
        return scored
