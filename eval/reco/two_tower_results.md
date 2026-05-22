# P2 神经双塔评估结果（消融）

> 评估脚本：`eval/reco/two_tower_eval.py` ｜ 数据：合成（同 P1.5 设置，结果可比）
> 设计见 `docs/recommendation-design.md` §4.2 A1 / §8 P2。

## 设置

- 合成数据：`seed=42`，80 用户，84 帖，每用户 30 行为（与 P1.5 完全一致）
- 双塔：冻结 bge(512) → 投影头 MLP(512→256→128)，in-batch 负采样 InfoNCE（temperature=0.05）
- 训练：742 个 train read 正样本对，200 epoch，Adam lr=1e-2，weight_decay=1e-4，dropout=0.1
- ground-truth：每用户 test 期 read 过的帖子（留出评估）

## 结果（Recall@20，与 P1.5 frozen_bge 直接可比）

| 召回器 | Recall@20 | NDCG@20 | HitRate@20 |
|---|---|---|---|
| frozen_bge（基线） | 0.5542 | 0.2859 | 0.8481 |
| two_tower | **0.4989** | 0.2547 | 0.7848 |

- 训练 InfoNCE loss：首轮 6.64 → 末轮 5.79（下降但有限）
- 过拟合诊断：two_tower **train** Recall@20=0.7108 vs **test**=0.4989，**gap +0.21**（明显过拟合）

## 判定：未达门槛 → 按方案 B 降级回冻结 bge

- 硬门槛：Recall@20 ≥ **0.6096**（frozen_bge 0.5542 +10%）
- two_tower 实测 **0.4989**，不仅没达门槛，反而**低于**冻结 bge。
- 依方案 B：**不采用双塔，召回主线保持冻结 bge 向量召回。**

## 分析（与预判一致）

设计稿 §4.2 与两份 review 早已预警，结果印证：

1. **语义已被冻结 bge 吃透**：合成帖子文本与用户 query 共享同板块关键词，bge 直接编码就能把同板块拉近，投影头可压榨的额外信号有限。
2. **明显过拟合**：742 对小样本 + 数万参数投影头，train-test gap 0.21，投影头记住了训练对而非学到泛化的兴趣表征（dropout/weight_decay 已加仍不足）。
3. **in-batch 负采样信号弱 + false negative**：同用户的多个正样本在 batch 内互为负样本，干扰对比学习。

这是一个**有价值的负面结论**：硬门槛机制成功避免了在无效方案上继续投入。双塔代码与 driver 保留在仓库，待将来有**真实阅读行为数据**（与生成器解耦的信号）后可重新评估——那才是双塔可能产生价值的场景。

## 复现

命令同 `baseline_eval.py`，将脚本换成 `eval/reco/two_tower_eval.py` 即可。
