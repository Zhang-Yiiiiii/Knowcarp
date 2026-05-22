# 推荐系统集成契约（给帖子后端 / 前端同学）

> 关联：`docs/recommendation-design.md`（完整设计）。本文聚焦**对接**：要让推荐
> 端到端跑起来，帖子后端需要提供什么、前端怎么调。术语已尽量白话化。

## 0. 一句话现状

推荐系统的**算法 + 离线评估已就绪**（`feature/reco-mvp` 分支，`backend/app/reco/`，全程 TDD、测试全绿；reco 模块 70+ 个测试，连同后端全仓 97 passed + 2 个真实 bge 慢测默认跳过），但**还没有真实数据源**：帖子板块后端、真实帖子、用户阅读行为埋点都还没建。因此对外接口 `GET /reco/recommendations` **目前默认返回 503**。本文说明补齐这条数据链路需要做什么。

推荐当前主线（双塔消融跑不赢已降级，详见 `eval/reco/two_tower_results.md`）：
**冻结 bge 向量召回 + 热度兜底 + 加权排序**。

---

## 1. 给帖子后端同学（王武略 / 张毅）：推荐需要什么

### 1.1 帖子数据：每篇帖子至少要有这些字段

推荐侧的帖子结构（见 `backend/app/reco/schemas.py` 的 `Post`）：

| 字段 | 类型 | 推荐里的用途 |
|---|---|---|
| `post_id` | str | 唯一标识 |
| `board_id` | str | 所属板块（板块偏好 / 多样性配额） |
| `title` | str | 标题（与正文一起喂给 bge 编码） |
| `content` | str | 正文（**bge 语义编码的主要输入**，越实质越好） |
| `created_at` | **数值**（int/float） | 发布时间（新鲜度、热度兜底排序用）。推荐侧对它做**算术**（freshness 归一化 = `created_at / max_created_at`），所以**必须是数值**——真实数据请传 epoch 秒等数值，**不要直接传 `datetime`**（会 `TypeError`） |

**板块 id**：当前用 7 个 —— `course / dining / dorm / library / club / career / transport`
（选课考务 / 食堂餐饮 / 宿舍后勤 / 图书馆 / 社团活动 / 就业实习 / 校园出行）。
这组是否对齐《需求规约》UC 的场景，是一个**待拍板项**（设计稿 §10 第 1 条），定了之后帖子板块和推荐两边用同一套板块 id。

### 1.2 阅读 / 点击行为埋点（**当前最大缺口**）

推荐的核心输入之一是「**用户读过哪些帖子**」，用于：① 刻画用户兴趣（用户向量 = 其搜索 + 已读帖子文本的聚合）；② 推荐时过滤已读；③ 热度统计。

现状：`logs/query_log.jsonl` **只有搜索行为**（`question / user_id / mode / timestamp`），**没有任何帖子阅读 / 点击记录**。需要新增「阅读事件」埋点：

| 字段 | 说明 |
|---|---|
| `user_id` | 用户标识。**注意**：现网 `query_log` 的 `user_id` 大量为空（接口契约里它是可选的）；推荐要能归属到用户，需保证**登录用户有稳定的 user_id** |
| `post_id` | 被阅读 / 点击的帖子 |
| `timestamp` | 发生时间（ISO 8601） |
| `dwell_ms`（可选） | 停留时长，将来可作更细的兴趣权重 |

埋点落点由后端 / 前端商定（仿 `query_log` 追加 JSONL，或入库一张 `read_events` 表均可）。

### 1.3 对接方式：实现两个仓储接口

推荐侧已用抽象接口与帖子后端**解耦**（`backend/app/reco/repository.py`）。帖子后端就位后，**提供这两个接口的真实实现**即可，推荐算法与流水线无需改动：

```python
class PostRepository(ABC):
    def get_post(self, post_id: str) -> Post | None: ...   # 按 id 取帖子
    def all_posts(self) -> list[Post]: ...                 # 全部帖子（建向量索引用）

class BehaviorRepository(ABC):
    def read_post_ids(self, user_id: str) -> set[str]: ... # 该用户已读帖子（过滤用）
```

> 离线 / 测试期注入的是合成实现（`InMemoryPostRepository` / `DatasetBehaviorRepository`），所以推荐的测试不依赖真实帖子库。真实实现读你们的帖子表 / 阅读事件即可。

---

## 2. 给前端同学：推荐 API 契约（草案，正式定前会同步）

```
GET /reco/recommendations?user_id=<可选>&limit=10&scene=feed
```

| 参数 | 说明 |
|---|---|
| `user_id` | 可选；缺省 / 匿名用户走冷启动兜底（热门），不报错 |
| `limit` | 1–50，默认 10 |
| `scene` | 当前仅 `feed`（保留以备扩展） |

响应：

```json
{
  "items": [
    { "post_id": "...", "title": "...", "board": "...", "reco_score": 0.87, "reason": "根据你的搜索与阅读兴趣推荐" }
  ]
}
```

- 字段沿用后端既有的 `{"items": [...]}` 外层风格。
- **`board` 即帖子的板块 id**：推荐内部叫 `Post.board_id`，对外响应字段名是 `board`（pipeline 完成这层映射）。
- `reason` 是给用户看的可空文案（如「近期热门」「最新发布」）。
- **`limit` 越界（<1 或 >50）返回 422**（FastAPI 参数校验默认），不是 400 / 503。
- **帖子后端未就绪时返回 503**（`{"detail": "推荐服务尚未接入真实数据..."}`），前端可据此先隐藏推荐入口或显示占位。

---

## 3. 接上真实数据的步骤（端到端 checklist）

1. **帖子后端**：建帖子模型（含 §1.1 字段）+ 阅读 / 点击事件埋点（§1.2）。
2. **推荐侧**：实现真实的 `PostRepository` / `BehaviorRepository`（读你们的帖子表 + 阅读事件）。
3. **推荐侧**：把 `app/api/dependencies.py` 的 `get_reco_pipeline` 从「默认 503」改成构造真实流水线（注入真实仓储 + `BgeTextEncoder`）。
4. **前端**：对接 `GET /reco/recommendations`，在帖子板块展示推荐列表。

完成 1–4 后推荐即可端到端跑通。在此之前，推荐保持「算法就绪、离线可验证、线上 503」状态。

---

## 4. 几个约定

- bge 编码器复用 `settings.embedding_model`（与 RAG 同一模型常量），保证用户向量 / 帖子向量 / RAG 三方**向量空间一致、可比**。
- ItemCF（协同过滤召回）当前是占位：它需要真实的多用户阅读重叠，等 §1.2 的阅读数据积累后再启用。
- 一旦有了真实阅读数据，神经双塔值得**重新评估**（当前在合成数据上跑不赢冻结 bge 已降级，真实数据是它可能产生价值的场景）。
