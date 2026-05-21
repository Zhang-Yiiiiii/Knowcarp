"""神经双塔召回（P2，设计稿 §4.2 A1）。

在冻结 bge 之上叠两个可训练投影头（MLP），用 in-batch 负采样的对比学习
（InfoNCE）训练。**带降级开关（方案 B）**：若在评估上跑不赢冻结 bge 基线
（硬门槛见 eval/reco/baseline_results.md），则不采用、退回冻结 bge。

本模块只承载模型 / 训练 / 召回逻辑；真实加载 bge + 训练 + 评估对比的
driver 在 eval/reco/two_tower_eval.py。
"""

from __future__ import annotations

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from app.reco.recall import BaseRecall
from app.reco.schemas import RecoDataset


class ProjectionTower(nn.Module):
    """单塔投影头：in_dim -> hidden -> out_dim（ReLU + dropout）。"""

    def __init__(
        self,
        in_dim: int = 512,
        hidden_dim: int = 256,
        out_dim: int = 128,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, out_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class TwoTowerModel(nn.Module):
    """用户塔 + 物品塔（结构相同、参数独立）。"""

    def __init__(
        self,
        in_dim: int = 512,
        hidden_dim: int = 256,
        out_dim: int = 128,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.user_tower = ProjectionTower(in_dim, hidden_dim, out_dim, dropout)
        self.item_tower = ProjectionTower(in_dim, hidden_dim, out_dim, dropout)

    def forward(
        self, user_vecs: torch.Tensor, item_vecs: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        return self.user_tower(user_vecs), self.item_tower(item_vecs)


def info_nce_loss(
    user_proj: torch.Tensor,
    item_proj: torch.Tensor,
    temperature: float = 0.05,
) -> torch.Tensor:
    """in-batch 负采样 InfoNCE：batch 内对角线为正样本对，其余为负样本。"""

    user_norm = F.normalize(user_proj, dim=1)
    item_norm = F.normalize(item_proj, dim=1)
    logits = (user_norm @ item_norm.t()) / temperature
    labels = torch.arange(user_norm.size(0), device=user_norm.device)
    return F.cross_entropy(logits, labels)


def train_two_tower(
    user_vectors,
    item_vectors,
    *,
    out_dim: int = 128,
    hidden_dim: int = 256,
    epochs: int = 100,
    lr: float = 1e-2,
    weight_decay: float = 1e-4,
    temperature: float = 0.05,
    dropout: float = 0.1,
    seed: int = 0,
) -> tuple[TwoTowerModel, list[float]]:
    """全批次训练双塔投影头。

    ``user_vectors[i]`` 与 ``item_vectors[i]`` 是一对正样本（同一交互）。
    weight_decay + dropout 用于抑制小数据过拟合。

    Returns:
        (训练好的 TwoTowerModel, 每个 epoch 的 loss 列表)。
    """

    torch.manual_seed(seed)
    user_tensor = torch.as_tensor(np.asarray(user_vectors), dtype=torch.float32)
    item_tensor = torch.as_tensor(np.asarray(item_vectors), dtype=torch.float32)
    in_dim = user_tensor.size(1)

    model = TwoTowerModel(in_dim, hidden_dim, out_dim, dropout)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)

    losses: list[float] = []
    model.train()
    for _ in range(epochs):
        optimizer.zero_grad()
        user_proj, item_proj = model(user_tensor, item_tensor)
        loss = info_nce_loss(user_proj, item_proj, temperature)
        loss.backward()
        optimizer.step()
        losses.append(float(loss.item()))
    model.eval()
    return model, losses


def build_training_pairs(
    dataset: RecoDataset,
    post_vectors: np.ndarray,
    post_id_to_idx: dict[str, int],
    user_vectors: dict[str, np.ndarray],
):
    """从 train 的 read 行为构造正样本对矩阵 ``(user_matrix, item_matrix)``。"""

    user_rows: list[np.ndarray] = []
    item_rows: list[np.ndarray] = []
    for event in dataset.train_events:
        if event.event_type != "read":
            continue
        if event.user_id not in user_vectors or event.target not in post_id_to_idx:
            continue
        user_rows.append(user_vectors[event.user_id])
        item_rows.append(post_vectors[post_id_to_idx[event.target]])

    if not user_rows:
        dim = post_vectors.shape[1] if post_vectors.size else 0
        empty = np.zeros((0, dim), dtype=np.float32)
        return empty, empty.copy()
    return (
        np.asarray(user_rows, dtype=np.float32),
        np.asarray(item_rows, dtype=np.float32),
    )


class TwoTowerRecall(BaseRecall):
    """用训练好的双塔做向量召回。

    输入预算好的 bge 向量（post_vectors / user_vectors），经各自塔投影后
    点积召回。冷启动（用户无 bge 向量）返回空，交由上层兜底。
    """

    def __init__(
        self,
        model: TwoTowerModel,
        post_ids,
        post_vectors: np.ndarray,
        user_vectors: dict[str, np.ndarray],
    ) -> None:
        self._post_ids = list(post_ids)
        model.eval()
        with torch.no_grad():
            post_tensor = torch.as_tensor(np.asarray(post_vectors), dtype=torch.float32)
            self._post_proj = model.item_tower(post_tensor).numpy()
            self._user_proj: dict[str, np.ndarray] = {}
            for user_id, vec in user_vectors.items():
                user_tensor = torch.as_tensor(
                    np.asarray(vec), dtype=torch.float32
                ).unsqueeze(0)
                self._user_proj[user_id] = (
                    model.user_tower(user_tensor).squeeze(0).numpy()
                )

    def recall(self, user_id: str, top_n: int) -> list[str]:
        if top_n <= 0 or not self._post_ids:
            return []
        user_proj = self._user_proj.get(user_id)
        if user_proj is None:
            return []
        scores = self._post_proj @ user_proj
        n = min(top_n, len(self._post_ids))
        top_idx = np.argsort(-scores, kind="stable")[:n]
        return [self._post_ids[int(i)] for i in top_idx]
