"""P1.5 基线评估 driver（真实加载 bge）。

在合成数据上，对比三条召回基线的 Recall@K / NDCG@K / HitRate@K：
  - random      ：随机召回（指标下限）
  - popularity  ：热度兜底（按 train 阅读次数 + 新鲜度）
  - frozen_bge  ：冻结 bge 向量召回（MVP 主线）

留出评估：用每个用户 test 期 read 过的帖子作为相关 ground-truth。
跑出的 frozen_bge 水位即 P2 双塔需要超越的硬门槛参照（设计稿 §6 / §8）。

用法（在仓库根 软件实训/Knowcarp-reco 下，用后端 venv 的 python）：
    Knowcarp-backend/.venv/Scripts/python.exe eval/reco/baseline_eval.py \\
        --bge-path "C:/Users/<you>/.cache/modelscope/hub/models/BAAI/bge-small-zh-v1___5"
也可用环境变量 RECO_BGE_MODEL_PATH 代替 --bge-path。
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.reco.data_sim import SyntheticDataGenerator
from app.reco.encoder import BgeTextEncoder
from app.reco.evaluation import RandomRecall, build_ground_truth, evaluate_recaller
from app.reco.recall import PopularityRecall, VectorRecall


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P1.5 召回基线评估")
    parser.add_argument(
        "--bge-path",
        default=os.environ.get("RECO_BGE_MODEL_PATH"),
        help="本地 bge 模型目录；缺省读环境变量 RECO_BGE_MODEL_PATH",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--n-users", type=int, default=80)
    parser.add_argument("--n-posts-per-board", type=int, default=12)
    parser.add_argument("--n-events-per-user", type=int, default=30)
    parser.add_argument("--ks", default="10,20", help="逗号分隔的 K 列表")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if not args.bge_path:
        print("错误：需要 --bge-path 或环境变量 RECO_BGE_MODEL_PATH 指向本地 bge 模型目录")
        return 1

    ks = [int(value) for value in args.ks.split(",")]

    print(
        f"[1/4] 生成合成数据 seed={args.seed} users={args.n_users} "
        f"posts/board={args.n_posts_per_board} events/user={args.n_events_per_user}"
    )
    dataset = SyntheticDataGenerator(
        seed=args.seed,
        n_users=args.n_users,
        n_posts_per_board=args.n_posts_per_board,
        n_events_per_user=args.n_events_per_user,
    ).generate()
    ground_truth = build_ground_truth(dataset)
    print(
        f"      帖子 {len(dataset.posts)}，用户 {len(dataset.users)}，"
        f"有 test 阅读记录的用户 {len(ground_truth)}"
    )

    print(f"[2/4] 加载 bge：{args.bge_path}")
    encoder = BgeTextEncoder(model_path=args.bge_path)

    print("[3/4] 构建召回器（frozen_bge 会触发 bge 编码全部帖子/用户）")
    recallers = {
        "random": RandomRecall(dataset, seed=args.seed),
        "popularity": PopularityRecall(dataset),
        "frozen_bge": VectorRecall(encoder=encoder, dataset=dataset),
    }

    print("[4/4] 评估")
    results: dict[str, dict[int, dict[str, float]]] = {}
    for k in ks:
        print(f"\n===== 指标 @{k} =====")
        print(f"{'baseline':<12}{'Recall':>9}{'NDCG':>9}{'HitRate':>9}{'#users':>8}")
        for name, recaller in recallers.items():
            metrics = evaluate_recaller(recaller, ground_truth, k)
            results.setdefault(name, {})[k] = metrics
            print(
                f"{name:<12}{metrics['recall']:>9.4f}{metrics['ndcg']:>9.4f}"
                f"{metrics['hit_rate']:>9.4f}{int(metrics['n_users']):>8}"
            )

    base_k = ks[-1]
    bge_recall = results["frozen_bge"][base_k]["recall"]
    print(
        f"\nP2 双塔硬门槛参照：需在 Recall@{base_k} 上较 frozen_bge "
        f"({bge_recall:.4f}) 相对提升 ≥10% → 即 ≥ {bge_recall * 1.10:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
