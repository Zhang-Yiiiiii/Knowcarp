"""P2 神经双塔评估 driver（真实加载 bge + 训练投影头）。

流程：合成数据 → bge 预算用户/帖子向量 → 用 train read 对训练双塔投影头
→ 在合成 test 集上对比 frozen_bge 与 two_tower 的 Recall@K，并对照硬门槛
（baseline_results.md：Recall@20 ≥ 0.6096）。附过拟合诊断（train vs test）。

按方案 B：双塔跑赢门槛则保留，否则降级回冻结 bge。

用法（仓库根 软件实训/ 下）：
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \\
      Knowcarp-backend/.venv/Scripts/python.exe \\
      Knowcarp-reco/eval/reco/two_tower_eval.py \\
      --bge-path "C:/Users/<you>/.cache/modelscope/hub/models/BAAI/bge-small-zh-v1___5"
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import os
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.reco.data_sim import SyntheticDataGenerator
from app.reco.encoder import BgeTextEncoder
from app.reco.evaluation import build_ground_truth, evaluate_recaller
from app.reco.recall import VectorRecall
from app.reco.two_tower import TwoTowerRecall, build_training_pairs, train_two_tower


def _post_text(post) -> str:
    return f"{post.title} {post.content}"


def compute_bge_vectors(dataset, encoder):
    """预算帖子向量与每用户的 train 行为聚合向量（bge，512 维）。"""

    post_ids = [post.post_id for post in dataset.posts]
    post_texts = [_post_text(post) for post in dataset.posts]
    post_vectors = encoder.encode(post_texts)
    post_id_to_idx = {pid: idx for idx, pid in enumerate(post_ids)}
    text_by_id = dict(zip(post_ids, post_texts))

    per_user: dict[str, list[str]] = defaultdict(list)
    for event in dataset.train_events:
        if event.event_type == "search":
            per_user[event.user_id].append(event.target)
        elif event.event_type == "read" and event.target in text_by_id:
            per_user[event.user_id].append(text_by_id[event.target])

    user_vectors: dict[str, np.ndarray] = {}
    for user_id, texts in per_user.items():
        if texts:
            user_vectors[user_id] = encoder.encode(texts).mean(axis=0)
    return post_ids, np.asarray(post_vectors), post_id_to_idx, user_vectors


def _train_ground_truth(dataset) -> dict[str, set[str]]:
    gt: dict[str, set[str]] = defaultdict(set)
    for event in dataset.train_events:
        if event.event_type == "read":
            gt[event.user_id].add(event.target)
    return dict(gt)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P2 双塔评估")
    parser.add_argument("--bge-path", default=os.environ.get("RECO_BGE_MODEL_PATH"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--n-users", type=int, default=80)
    parser.add_argument("--n-posts-per-board", type=int, default=12)
    parser.add_argument("--n-events-per-user", type=int, default=30)
    parser.add_argument("--epochs", type=int, default=200)
    parser.add_argument("--k", type=int, default=20)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if not args.bge_path:
        print("错误：需要 --bge-path 或环境变量 RECO_BGE_MODEL_PATH")
        return 1

    print(f"[1/5] 生成合成数据 seed={args.seed} users={args.n_users}")
    dataset = SyntheticDataGenerator(
        seed=args.seed,
        n_users=args.n_users,
        n_posts_per_board=args.n_posts_per_board,
        n_events_per_user=args.n_events_per_user,
    ).generate()
    test_gt = build_ground_truth(dataset)
    train_gt = _train_ground_truth(dataset)

    print(f"[2/5] 加载 bge 并预算向量：{args.bge_path}")
    encoder = BgeTextEncoder(model_path=args.bge_path)
    post_ids, post_vectors, post_id_to_idx, user_vectors = compute_bge_vectors(
        dataset, encoder
    )

    print("[3/5] 构造正样本对并训练双塔投影头")
    user_matrix, item_matrix = build_training_pairs(
        dataset, post_vectors, post_id_to_idx, user_vectors
    )
    print(f"      训练正样本对 {len(user_matrix)}")
    model, losses = train_two_tower(user_matrix, item_matrix, epochs=args.epochs, seed=args.seed)

    print("[4/5] 构建召回器")
    frozen = VectorRecall(encoder=encoder, dataset=dataset)
    two_tower = TwoTowerRecall(model, post_ids, post_vectors, user_vectors)

    print("[5/5] 评估\n")
    k = args.k
    frozen_test = evaluate_recaller(frozen, test_gt, k)
    tt_test = evaluate_recaller(two_tower, test_gt, k)
    tt_train = evaluate_recaller(two_tower, train_gt, k)

    print(f"训练 InfoNCE loss：首轮 {losses[0]:.4f} → 末轮 {losses[-1]:.4f}")
    print(f"\n{'召回器':<14}{'Recall@'+str(k):>12}{'NDCG@'+str(k):>12}{'HitRate@'+str(k):>12}")
    print(f"{'frozen_bge':<14}{frozen_test['recall']:>12.4f}{frozen_test['ndcg']:>12.4f}{frozen_test['hit_rate']:>12.4f}")
    print(f"{'two_tower':<14}{tt_test['recall']:>12.4f}{tt_test['ndcg']:>12.4f}{tt_test['hit_rate']:>12.4f}")

    threshold = frozen_test["recall"] * 1.10
    passed = tt_test["recall"] >= threshold
    print(
        f"\n过拟合诊断（two_tower）：train Recall@{k}={tt_train['recall']:.4f} "
        f"vs test Recall@{k}={tt_test['recall']:.4f} "
        f"(gap {tt_train['recall'] - tt_test['recall']:+.4f})"
    )
    print(
        f"\n硬门槛：two_tower Recall@{k} 需 ≥ {threshold:.4f}"
        f"（frozen_bge {frozen_test['recall']:.4f} +10%）"
    )
    verdict = "跑赢门槛，保留双塔" if passed else "未达门槛，按方案 B 降级回冻结 bge"
    print(f"判定：{verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
