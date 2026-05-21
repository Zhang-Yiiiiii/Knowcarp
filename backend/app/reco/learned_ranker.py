"""学习排序（P6，设计稿 §4.4 v2）。

用模拟点击反馈训练一个逻辑回归（torch），把候选的多路信号映射为点击概率，
替代 WeightedScorer 的人工线性加权。接口与 WeightedScorer 兼容
（``score_one`` / ``rank``），可在 pipeline 里直接替换。

属可选增强：当前合成数据下信号已被人工加权吃得差不多，学习排序的收益
有限；保留实现，待有真实点击反馈后更有价值。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace

import numpy as np

from app.reco.ranking import ScoredCandidate


class LogisticRanker:
    """信号 → 点击概率 的逻辑回归打分器（推理用 numpy，不依赖 torch）。"""

    def __init__(
        self,
        feature_names: Sequence[str],
        weights: Sequence[float],
        bias: float = 0.0,
    ) -> None:
        self._feature_names = list(feature_names)
        self._weights = np.asarray(weights, dtype=float)
        self._bias = float(bias)

    def predict_proba_one(self, candidate: ScoredCandidate) -> float:
        """预测该候选的点击概率。"""

        features = np.array(
            [candidate.signals.get(name, 0.0) for name in self._feature_names],
            dtype=float,
        )
        logit = float(self._weights @ features + self._bias)
        return 1.0 / (1.0 + np.exp(-logit))

    def score_one(self, candidate: ScoredCandidate) -> float:
        """打分即预测点击概率（与 WeightedScorer 接口兼容）。"""

        return self.predict_proba_one(candidate)

    def rank(self, candidates: Iterable[ScoredCandidate]) -> list[ScoredCandidate]:
        """按预测点击概率降序排序。"""

        scored = [replace(c, score=self.score_one(c)) for c in candidates]
        scored.sort(key=lambda c: (-c.score, c.post_id))
        return scored


def train_logistic_ranker(
    features,
    labels,
    feature_names: Sequence[str],
    *,
    epochs: int = 200,
    lr: float = 0.1,
    weight_decay: float = 0.0,
    seed: int = 0,
) -> LogisticRanker:
    """用 (特征, 0/1 标签) 训练逻辑回归，返回可用于排序的 LogisticRanker。

    Args:
        features: 形如 (n_samples, n_features) 的特征矩阵。
        labels: 长度 n_samples 的 0/1 点击标签。
        feature_names: 各特征列对应的信号名（与候选 signals 的键一致）。
    """

    import torch
    from torch import nn

    torch.manual_seed(seed)
    feature_tensor = torch.as_tensor(np.asarray(features), dtype=torch.float32)
    label_tensor = torch.as_tensor(np.asarray(labels), dtype=torch.float32).reshape(-1, 1)
    n_features = feature_tensor.shape[1]

    model = nn.Linear(n_features, 1)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
    loss_fn = nn.BCEWithLogitsLoss()

    model.train()
    for _ in range(epochs):
        optimizer.zero_grad()
        loss = loss_fn(model(feature_tensor), label_tensor)
        loss.backward()
        optimizer.step()

    weights = model.weight.detach().numpy().reshape(-1)
    bias = float(model.bias.detach().item())
    return LogisticRanker(feature_names, weights=weights, bias=bias)
