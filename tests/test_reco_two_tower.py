"""Tests for the P2 two-tower recall.

使用 torch，但**不加载 bge**：投影头/损失/训练/召回都用构造的小向量验证。
"""

from pathlib import Path
import sys

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

import torch

from app.reco.schemas import BehaviorEvent, Board, Post, RecoDataset, SyntheticUser
from app.reco.two_tower import (
    ProjectionTower,
    TwoTowerModel,
    TwoTowerRecall,
    build_training_pairs,
    info_nce_loss,
    train_two_tower,
)


def test_projection_tower_output_shape() -> None:
    """投影头把 (n, 512) 映射到 (n, 128)。"""

    tower = ProjectionTower(in_dim=512, out_dim=128)
    out = tower(torch.zeros(5, 512))
    assert out.shape == (5, 128)


def test_two_tower_model_returns_two_projections() -> None:
    """双塔分别输出用户/物品投影。"""

    model = TwoTowerModel(in_dim=16, out_dim=8)
    user_proj, item_proj = model(torch.zeros(3, 16), torch.zeros(4, 16))
    assert user_proj.shape == (3, 8)
    assert item_proj.shape == (4, 8)


def test_info_nce_loss_rewards_aligned_pairs() -> None:
    """对齐的正样本对损失低于随机不相关的。"""

    eye = torch.eye(4)
    aligned = info_nce_loss(eye, eye, temperature=0.05)
    torch.manual_seed(0)
    random_loss = info_nce_loss(torch.randn(4, 8), torch.randn(4, 8), temperature=0.05)
    assert float(aligned) < float(random_loss)


def test_train_two_tower_reduces_loss() -> None:
    """在可分数据上训练后，末轮 loss 低于首轮。"""

    rng = np.random.default_rng(0)
    n_concepts = 8
    bases = rng.normal(size=(n_concepts, 16))
    concept_ids = rng.integers(0, n_concepts, size=32)
    user_vecs = bases[concept_ids] + 0.05 * rng.normal(size=(32, 16))
    item_vecs = bases[concept_ids] + 0.05 * rng.normal(size=(32, 16))

    _, losses = train_two_tower(
        user_vecs, item_vecs, out_dim=8, hidden_dim=32, epochs=120, seed=0
    )
    assert losses[-1] < losses[0]


def test_build_training_pairs_from_read_events() -> None:
    """只从 train 的 read 行为构造正样本对，跳过 search。"""

    posts = (Post("p1", "A", "t", "c", 0), Post("p2", "A", "t", "c", 1))
    post_vectors = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    post_id_to_idx = {"p1": 0, "p2": 1}
    user_vectors = {"u1": np.array([0.5, 0.5], dtype=np.float32)}
    dataset = RecoDataset(
        (Board("A", "A", ("a",)),),
        posts,
        (SyntheticUser("u1", {"A": 1.0}),),
        train_events=(
            BehaviorEvent("u1", "read", "p1", "A", 0),
            BehaviorEvent("u1", "search", "q", "A", 1),  # 跳过
            BehaviorEvent("u1", "read", "p2", "A", 2),
        ),
        val_events=(),
        test_events=(),
    )

    user_matrix, item_matrix = build_training_pairs(
        dataset, post_vectors, post_id_to_idx, user_vectors
    )
    assert user_matrix.shape == (2, 2)
    assert item_matrix.shape == (2, 2)
    assert np.allclose(item_matrix[0], [1.0, 0.0])
    assert np.allclose(item_matrix[1], [0.0, 1.0])


def test_two_tower_recall_returns_top_n_and_cold_start() -> None:
    """双塔召回返回 top_n；冷启动用户返回空。"""

    torch.manual_seed(0)
    model = TwoTowerModel(in_dim=4, out_dim=4)
    post_ids = ["p1", "p2", "p3"]
    post_vectors = np.eye(3, 4, dtype=np.float32)
    user_vectors = {"u1": np.array([1, 0, 0, 0], dtype=np.float32)}

    recaller = TwoTowerRecall(model, post_ids, post_vectors, user_vectors)
    result = recaller.recall("u1", top_n=2)
    assert len(result) == 2
    assert all(pid in post_ids for pid in result)
    assert recaller.recall("u-cold", top_n=2) == []
