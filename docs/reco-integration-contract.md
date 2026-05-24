# 推荐系统集成契约（给帖子后端 / 前端同学）

> 关联：`docs/recommendation-design.md`（完整设计）。本文聚焦**对接**：要让推荐
> 端到端跑起来，帖子后端需要提供什么、前端怎么调。术语已尽量白话化。

## 0. 一句话现状

推荐系统的**算法 + 离线评估已就绪**（`backend/app/reco/`）。当前仓库已补一个最小帖子库、互动接口和推荐行为埋点：`GET /reco/recommendations` 已接入在线推荐流水线，帖子数据来自 SQLite 最小帖子库；`/posts/{post_id}`、帖子点赞、评论、回复、评论点赞和 `POST /posts/events` 可用于前端联调。它已经能用阅读/互动事件做已消费过滤和向量兴趣增强，但还不是基于大规模真实阅读行为训练出的完整个性化推荐；真实帖子发布 / 管理仓储仍是后续工作。

推荐算法模块当前主线（双塔消融跑不赢已降级，详见 `eval/reco/two_tower_results.md`）：
**冻结 bge 向量召回 + 热度兜底 + 加权排序**。

当前对外 `GET /reco/recommendations` 使用真实帖子库适配的在线流水线：本地 bge 模型可用时加入搜索日志语义召回，不可用时自动降级到热度 / 新鲜度兜底。

---

## 1. 给帖子后端同学（王武略 / 张毅）：推荐还需要什么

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
这组是否对齐《需求规约》UC 的场景，是一个**待拍板项**（设计稿 §10 第 1 条），定了之后帖子板块和推荐两边用同一套板块 id。当前最小帖子库里已有 `library / service / dorm` 等示例板块，后续接真实帖子库时需要统一映射。

### 1.2 阅读 / 点击行为埋点（**MVP 已接入**）

推荐的核心输入之一是「**用户读过哪些帖子**」，用于：① 刻画用户兴趣（用户向量 = 其搜索 + 已读帖子文本的聚合）；② 推荐时过滤已读；③ 热度统计。

现状：`logs/query_log.jsonl` 保存搜索行为（`question / user_id / mode / timestamp`）；在线推荐在每次请求时读取当前 `user_id` 最近 20 条搜索，因此聊天页新增搜索后下一次推荐即可生效。帖子行为通过 `POST /posts/events` 写入 SQLite 的 `post_events` 表。前端当前上报 `impression`、`read`、`comment_open`、`like` 四类事件，其中 `read`、`comment_open`、`like` 会用于推荐过滤和兴趣画像。

| 字段 | 说明 |
|---|---|
| `user_id` | 用户标识。**注意**：现网 `query_log` 的 `user_id` 大量为空（接口契约里它是可选的）；推荐要能归属到用户，需保证**登录用户有稳定的 user_id** |
| `post_id` | 被阅读 / 点击的帖子 |
| `timestamp` | 发生时间（ISO 8601） |
| `dwell_ms`（可选） | 停留时长，将来可作更细的兴趣权重 |

当前 `dwell_ms` 字段已预留，但前端 MVP 暂传 `null`。

### 1.3 对接方式：补齐真实仓储接口

推荐侧已用抽象接口与帖子后端**解耦**（`backend/app/reco/repository.py`）。当前最小帖子库可支撑展示联调；要升级为真实个性化推荐，需要提供这两个接口的真实实现，推荐算法与流水线无需改动：

```python
class PostRepository(ABC):
    def get_post(self, post_id: str) -> Post | None: ...   # 按 id 取帖子
    def all_posts(self) -> list[Post]: ...                 # 全部帖子（建向量索引用）

class BehaviorRepository(ABC):
    def read_post_ids(self, user_id: str) -> set[str]: ... # 该用户已读帖子（过滤用）
```

> 离线 / 测试期注入的是合成实现（`InMemoryPostRepository` / `DatasetBehaviorRepository`），所以推荐的测试不依赖真实帖子库。在线实现已由 `PostStoreRepository` / `OnlineBehaviorRepository` 读取 SQLite 帖子表和 `post_events`。

---

## 2. 给前端同学：推荐 API 契约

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
    {
      "post_id": "...",
      "title": "...",
      "board": "...",
      "reco_score": 1.0,
      "reason": "近期热门",
      "content": "帖子正文",
      "author_name": "图书馆向导",
      "like_count": 104,
      "comment_count": 18,
      "liked_by_me": false
    }
  ]
}
```

- 字段沿用后端既有的 `{"items": [...]}` 外层风格。
- **`board` 即帖子的板块 id**。
- `reason` 是给用户看的可空文案（如「根据你的搜索与阅读兴趣推荐」「近期热门」「最新发布」）。
- `content`、`author_name` 和互动字段来自最小帖子库；`user_id` 为空时 `liked_by_me=false`。
- **`limit` 越界（<1 或 >50）返回 422**（FastAPI 参数校验默认），不是 400 / 503。
- 当前本地库会按 `post_id` 自动补齐内置示例帖子；同一 `post_id` 的标题、正文、作者、发布时间、板块或计数字段变化时，会用种子文件刷新帖子基础数据，但不会重灌评论、点赞或行为埋点。

---

## 3. 接上真实数据的步骤（端到端 checklist）

1. **帖子后端**：在当前最小帖子库之外，补真实帖子发布 / 管理仓储，并统一 §1.1 字段。
2. **帖子后端 / 前端**：当前已补阅读 / 点击事件埋点（§1.2）；后续可补停留时长、分享、评论发布等更细信号。
3. **推荐侧**：当前已实现最小帖子库的 `PostRepository` 适配和 SQLite 行为事件版 `BehaviorRepository`。
4. **推荐侧**：把真实帖子发布 / 管理仓储替换到在线流水线，并继续注入 `BgeTextEncoder`。
5. **前端**：保持调用 `GET /reco/recommendations`，由后端从 MVP 信息流平滑升级为个性化推荐。

完成 1–5 后推荐即可从“帖子库列表”升级为真实个性化推荐。

---

## 4. 几个约定

- bge 编码器复用 `settings.embedding_model`（与 RAG 同一模型常量），保证用户向量 / 帖子向量 / RAG 三方**向量空间一致、可比**。在线接口只在 `RECO_BGE_MODEL_PATH` 指向本地可用模型目录时启用向量召回，避免请求时联网下载模型。
- ItemCF（协同过滤召回）当前是占位：它需要更多真实的多用户阅读重叠，等 §1.2 的阅读数据积累后再启用。
- 一旦有了真实阅读数据，神经双塔值得**重新评估**（当前在合成数据上跑不赢冻结 bge 已降级，真实数据是它可能产生价值的场景）。
