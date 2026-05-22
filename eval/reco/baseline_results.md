# P1.5 召回基线评估结果

> 评估脚本：`eval/reco/baseline_eval.py` ｜ 数据：合成（`SyntheticDataGenerator`）
> 设计见 `docs/recommendation-design.md` §6 / §8 P1.5。复现命令见文末。

## 设置

- 合成数据：`seed=42`，80 用户，7 板块 × 12 帖 = 84 帖，每用户 30 条行为
- ground-truth：每个用户 **test 期 read 过的帖子**（留出评估）；79 个用户有 test 阅读记录
- 召回器：random（随机）/ popularity（train 阅读次数 + 新鲜度）/ frozen_bge（冻结 bge 向量召回）

## 结果

| 基线 | Recall@10 | NDCG@10 | HitRate@10 | Recall@20 | NDCG@20 | HitRate@20 |
|---|---|---|---|---|---|---|
| random | 0.138 | 0.088 | 0.354 | 0.247 | 0.125 | 0.570 |
| popularity | 0.108 | 0.083 | 0.291 | 0.240 | 0.124 | 0.519 |
| **frozen_bge** | **0.265** | **0.185** | **0.532** | **0.554** | **0.286** | **0.848** |

## 结论

1. **冻结 bge 向量召回显著领先**——Recall@20 约为 random / popularity 的 2.2 倍，MVP 主线站得住。
2. **popularity 略低于 random**——合成数据热度信号弱（相关帖按各用户兴趣分布采样，不集中于热门帖）。
3. **P2 双塔硬门槛**：Recall@20 需 ≥ **0.6096**（frozen_bge 0.554 + 10%），否则按方案 B 降级回冻结 bge。

## 重要说明（自证偏差）

本评估基于合成数据，合成帖子文本与用户 query 共享同板块关键词，bge 天然易匹配。
这些绝对数字有自证偏差，**仅用于 P2 的相对比较**（双塔 vs 冻结 bge 在同一合成数据上），
不代表真实泛化。真实泛化需等帖子板块埋点 + 真实阅读数据积累后再评估。

## 复现

在仓库根（`软件实训/`）下运行：

```
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  Knowcarp-backend/.venv/Scripts/python.exe \
  Knowcarp-reco/eval/reco/baseline_eval.py \
  --bge-path "C:/Users/<you>/.cache/modelscope/hub/models/BAAI/bge-small-zh-v1___5"
```

也可用环境变量 `RECO_BGE_MODEL_PATH` 代替 `--bge-path`。
