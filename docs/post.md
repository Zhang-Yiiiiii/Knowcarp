# 帖子 Post 模块说明

## 文档目的

本文档说明 KnowCarp 当前帖子模块的真实实现状态，主要面向后端、前端和联调开发。事实来源以代码为准，重点覆盖帖子发布、信息流、单帖详情、删除、点赞、评论、回复、评论点赞、推荐适配和前端调用链。

帖子模块当前仍是 MVP：已有 SQLite 最小帖子库、用户发帖、作者删除、互动接口和推荐行为埋点，可以支撑前端 `/posts` 页面联调；尚未实现管理后台、权限认证和完整个性化行为闭环。

## 代码入口

| 位置 | 职责 |
| --- | --- |
| `backend/app/api/endpoints/recommendations.py` | 暴露 `GET /reco/recommendations`，返回帖子信息流。 |
| `backend/app/api/endpoints/posts.py` | 暴露帖子发布、单帖详情、作者删除、帖子点赞、评论、回复、评论点赞和行为埋点接口。 |
| `backend/app/persistence/post_store.py` | SQLite 持久化层，管理帖子、作者用户标识、点赞、评论、行为埋点，并从种子文件读取本地演示数据。 |
| `backend/app/models/schemas.py` | 帖子和推荐接口的 Pydantic 请求 / 响应模型。 |
| `backend/app/reco/online.py` | 把真实帖子库适配到推荐流水线，提供向量召回和热度兜底。 |
| `backend/app/reco/pipeline.py` | 推荐流水线：多路召回、加权排序、重排过滤、生成推荐理由。 |
| `frontend/src/api/chatApi.ts` | `fetchRecommendations` 封装推荐信息流请求。 |
| `frontend/src/api/postsApi.ts` | 封装帖子发布、删除、点赞、评论读取、评论发布和评论点赞请求。 |
| `frontend/src/pages/PostsPage.tsx` | 帖子页主界面，加载推荐流并管理发布子界面、作者删除、正文和评论展开状态。 |
| `frontend/src/features/posts/` | 帖子操作栏、评论区和占位弹窗组件。 |
| `tests/test_posts_api.py` | 后端帖子接口和持久化行为测试。 |
| `tests/test_reco_api.py` | 推荐接口契约和在线流水线接入测试。 |
| `frontend/src/api/postsApi.test.ts` | 前端帖子 API 封装测试。 |

## 后端接口

### 推荐信息流

`GET /reco/recommendations?user_id=<user_id>&limit=10&scene=feed&sort=recommended`

- `user_id` 可选；缺省时推荐流水线使用 `"anonymous"`，帖子用户态读取时不带用户 ID，因此 `liked_by_me=false`。
- `limit` 默认 `10`，FastAPI 校验范围为 `1` 到 `50`。
- `scene` 当前只接受 `feed`，端点内部暂时丢弃该参数，保留给后续场景扩展。
- `sort` 默认 `recommended`；`recommended` 调用 `RecommendationPipeline.recommend()` 得到推荐 ID、标题、板块、分数和理由，再用 `PostStore.get_post()` 补齐正文、作者、点赞数、评论数、当前用户点赞状态和发布时间。
- `sort=hot` 直接调用 `PostStore.list_hot_posts()`，按 `like_count * 3 + read_count * 2 + comment_count * 4` 返回全局热门帖子，推荐理由为“热门互动”；`read_count` 来自 `post_events` 中的 `read` 行为，`comment_count` 使用评论表实时派生。
- `sort=latest` 直接调用 `PostStore.list_posts()`，按 `created_at DESC, like_count DESC, post_id ASC` 返回真实帖子库中的最新帖子，推荐理由为“最新发布”。
- `disable_consumed_filter` 默认 `false`；仅用于本地开发调试推荐效果，设为 `true` 时 `recommended` 流不再过滤 `read`、`comment_open`、`like` 标记过的已消费帖子。该参数不影响 `sort=hot` 和 `sort=latest`。
- 用户发布或删除帖子成功后，后端会清空在线推荐流水线缓存；下一次 `recommended` 请求会重新读取帖子库，因此新帖和删除结果会同步进入推荐流。

返回字段由 `RecommendationResponse` / `RecoItemModel` 定义：

| 字段 | 说明 |
| --- | --- |
| `post_id` | 帖子 ID。 |
| `title` | 帖子标题。 |
| `board` | 板块标识，例如 `social`、`service`、`dorm`。 |
| `reco_score` | 推荐排序分，保留 6 位小数。 |
| `reason` | 推荐理由，例如“根据你的搜索与阅读兴趣推荐”“近期热门”“热门互动”“最新发布”。 |
| `content` | 帖子正文；推荐项失配时可能为空。 |
| `author_name` | 作者展示名；推荐项失配时可能为空。 |
| `author_user_id` | 作者用户标识；用户发布帖为发布时的 `user_id`，种子帖通常为 `null`。 |
| `like_count` | 帖子点赞数。 |
| `comment_count` | 评论总数，口径为主评论 + 一层回复。 |
| `liked_by_me` | 当前用户是否已点赞。 |
| `created_at` | 帖子发布时间，ISO 8601 字符串。 |

### 发布帖子

`POST /posts?user_id=<user_id>`

- `user_id` 必填，长度为 `1` 到 `100`；当前项目尚无登录系统，因此以该值作为作者身份。
- 请求体由 `PostCreateRequest` 定义，包含 `title`、`content`、`board`。
- `title` 长度限制为 `1` 到 `40`；`content` 长度限制为 `1` 到 `1500`；`board` 长度限制为 `1` 到 `50`。
- 持久化前会对标题、正文、板块和用户 ID 执行 `strip()`。
- 发布成功返回 `201` 和 `PostDetailResponse`，其中 `author_user_id` 等于当前 `user_id`，`like_count=0`、`comment_count=0`、`liked_by_me=false`。
- 前端发布表单为非全屏子界面，包含板块选择、标题和正文实时字数提示；标题或正文为空、超出限制或提交中时禁用发布按钮。

### 单帖详情

`GET /posts/{post_id}?user_id=<user_id>`

- `user_id` 可选，传入后返回当前用户点赞状态。
- 未找到帖子时返回 `404`，错误信息为“帖子不存在。”。
- 详情响应由 `PostDetailResponse` 定义，包含 `post_id`、`title`、`board`、`content`、`author_name`、`author_user_id`、`created_at`、`like_count`、`comment_count`、`liked_by_me`。

### 删除帖子

`DELETE /posts/{post_id}?user_id=<user_id>`

- `user_id` 必填，长度为 `1` 到 `100`。
- 只有帖子行里的 `author_user_id` 与当前 `user_id` 一致时允许删除。
- 删除成功返回 `204 No Content`。
- 未找到帖子时返回 `404`，错误信息为“帖子不存在。”。
- 非作者删除时返回 `403`，错误信息为“只能删除自己发布的帖子。”。
- 删除采用物理删除；`post_likes`、`post_comments`、`post_comment_likes` 和 `post_events` 通过外键级联清理。
- 前端只对 `author_user_id === settings.userId` 的帖子展示“我发布的”和删除菜单，但后端仍是权限最终校验点。

### 帖子点赞

`POST /posts/{post_id}/like?user_id=<user_id>`

`DELETE /posts/{post_id}/like?user_id=<user_id>`

- `user_id` 必填，长度为 `1` 到 `100`；缺失时 FastAPI 返回 `422`。
- 点赞和取消点赞都按 `(post_id, user_id)` 幂等处理。
- 重复点赞不会重复增加 `like_count`；重复取消点赞不会继续减少计数。
- 未找到帖子时返回 `404`。

响应由 `PostInteractionResponse` 定义，返回最新 `post_id`、`like_count`、`comment_count`、`liked_by_me`。

### 评论列表

`GET /posts/{post_id}/comments?user_id=<user_id>&sort=default`

- `user_id` 可选，传入后返回每条评论 / 回复的 `liked_by_me`。
- `sort` 支持 `default` 和 `latest`。
- `default` 排序：`like_count DESC, created_at DESC, comment_id ASC`。
- `latest` 排序：`created_at DESC, comment_id ASC`。
- 只返回主评论及其一层回复；当前不支持三级嵌套展示。
- 未找到帖子时返回 `404`。

评论列表响应由 `PostCommentListResponse` 定义：

| 字段 | 说明 |
| --- | --- |
| `post_id` | 当前帖子 ID。 |
| `sort` | 实际排序方式。 |
| `items` | 主评论列表，每条主评论的 `replies` 包含一层回复。 |

单条评论 / 回复由 `PostCommentResponse` 定义，包含 `comment_id`、`post_id`、`parent_comment_id`、`author_name`、`content`、`created_at`、`like_count`、`liked_by_me`、`reply_count`、`replies`、`post_comment_count`。

### 发布评论或回复

`POST /posts/{post_id}/comments?user_id=<user_id>`

请求体：

```json
{
  "content": "这个提醒很实用。",
  "parent_comment_id": null
}
```

- `user_id` 必填，长度为 `1` 到 `100`。
- `content` 必填，长度为 `1` 到 `1000`，持久化前会执行 `strip()`。
- `parent_comment_id=null` 时创建主评论。
- `parent_comment_id` 指向主评论时创建一层回复。
- 如果 `parent_comment_id` 指向一条回复，后端抛出 `ValueError` 并由端点转为 `422`，错误信息为“回复只能挂在主评论下。”。
- 未找到帖子或父评论时返回 `404`。
- 新评论作者名由 `PostStore._author_name_for_user()` 从 `user_id.strip()` 派生；空字符串兜底为“校园同学”。

发布成功后返回新评论对象，并带 `post_comment_count`，表示该帖当前真实评论总数。评论列表接口返回的已有评论中，该字段通常为 `null`。

### 评论点赞

`POST /posts/{post_id}/comments/{comment_id}/like?user_id=<user_id>`

`DELETE /posts/{post_id}/comments/{comment_id}/like?user_id=<user_id>`

- `user_id` 必填，长度为 `1` 到 `100`。
- 点赞和取消点赞按 `(comment_id, user_id)` 幂等处理。
- 未找到帖子或评论时返回 `404`。
- 响应由 `PostCommentInteractionResponse` 定义，包含 `comment_id`、`post_id`、`like_count`、`liked_by_me`。

## SQLite 持久化

帖子模块使用 `Settings.app_sqlite_path` 指向的业务库，默认路径为 `data/state/knowcarp.sqlite3`。`PostStore._connect()` 会创建父目录、开启 `row_factory`，并执行 `PRAGMA foreign_keys = ON`。

### 帖子基础对象字段

后端持久化层的帖子基础对象对应 `PostRecord`，由 `posts` 表字段和少量实时派生字段组成。推荐信息流、热门信息流、最新信息流和单帖详情都会基于这组字段返回帖子内容。

| 字段 | 来源 | 说明 |
| --- | --- | --- |
| `post_id` | `posts.post_id` | 帖子唯一 ID，种子帖使用固定 ID，用户发布帖使用 `post-<uuid>` 格式。 |
| `board` | `posts.board` | 板块标识，例如 `general`、`social`、`dorm`、`service`、`library`。 |
| `title` | `posts.title` | 帖子标题；用户发布时限制 1 到 40 字。 |
| `content` | `posts.content` | 帖子正文；用户发布时限制 1 到 1500 字。 |
| `author_name` | `posts.author_name` | 作者展示名；用户发布帖由 `user_id` 派生，种子帖来自种子文件。 |
| `author_user_id` | `posts.author_user_id` | 作者用户标识；用户发布帖等于发布时的 `user_id`，种子帖通常为 `null`。 |
| `created_at` | `posts.created_at` | 帖子发布时间，ISO 8601 字符串。 |
| `like_count` | `posts.like_count` | 帖子点赞数，帖子点赞 / 取消点赞时同步增减。 |
| `comment_count` | 实时派生 | 公开接口以评论表实时统计为准，口径为主评论 + 一层回复总数。 |
| `liked_by_me` | 实时派生 | 当前请求用户是否已点赞；只有请求传入 `user_id` 时才可能为 `true`。 |

说明：

- `reco_score` 和 `reason` 不是帖子基础字段，而是推荐接口为了展示排序结果补充的字段。
- `sort=hot` 的热度分数不落库，接口请求时按 `like_count * 3 + read_count * 2 + comment_count * 4` 实时计算。
- `read_count` 不在 `posts` 表中保存，来自 `post_events` 中 `event_type='read'` 的行为记录。

`PostStore._ensure_schema()` 首次访问时创建以下表：

| 表 | 主键 | 作用 |
| --- | --- | --- |
| `posts` | `post_id` | 保存帖子基础信息、作者展示名、作者用户标识、创建时间、点赞数和评论数字段。 |
| `post_likes` | `(post_id, user_id)` | 保存用户对帖子的点赞状态。 |
| `post_comments` | `comment_id` | 保存主评论和一层回复，通过 `parent_comment_id` 表示父评论。 |
| `post_comment_likes` | `(comment_id, user_id)` | 保存用户对评论 / 回复的点赞状态。 |
| `post_events` | `event_id` | 保存推荐曝光、阅读全文、评论展开和点赞成功事件。 |

索引：

- `idx_posts_feed_order`：按 `created_at DESC, like_count DESC` 支持信息流排序。
- `idx_post_comments_post_parent`：按 `post_id, parent_comment_id, like_count DESC, created_at DESC` 支持评论区查询。
- `idx_post_events_user_type_post`：按 `user_id, event_type, post_id` 支持推荐过滤已消费帖子。
- `idx_post_events_type_post`：按 `event_type, post_id` 支持热门排序统计阅读全文次数。

计数规则：

- `like_count` 存在 `posts` 和 `post_comments` 表中，点赞 / 取消点赞时增减。
- `posts.comment_count` 在创建评论时会自增，但公开读取时以 `SELECT COUNT(*) FROM post_comments WHERE post_id = ?` 的实时结果为准。
- 因此接口侧 `comment_count` 的真实口径是评论表中的主评论 + 一层回复总数，测试要求它与评论区加载出的条目数量一致。

## 种子数据

`PostStore` 会在建表后读取帖子种子文件，并调用 `_seed_posts()` 和 `_seed_comments_for_posts()` 写入本地演示数据。默认文件为 `data/seed/posts.json`，可通过环境变量 `POST_SEED_DATA_PATH` 覆盖。该文件不放在 `data/raw` 下，避免被知识库索引流程当作 RAG 原始资料导入。

种子文件要求包含两个顶层数组：

- `posts`：每条帖子包含 `post_id`、`board`、`title`、`content`、`author_name`、`created_at`、`like_count`、`comment_count`。
- `comments`：每条评论包含 `comment_id`、`post_id`、`parent_comment_id`、`author_name`、`content`、`created_at`、`like_count`。

如果种子文件缺失、JSON 解析失败或字段结构不合法，首次访问帖子相关功能时会直接抛出明确错误，不再静默使用代码内置兜底数据。

当前默认种子文件包含两条帖子和 21 条评论：

| 默认 `post_id` | `board` | 标题 | 作者 | `like_count` | 种子评论数 |
| --- | --- | --- | --- | --- | --- |
| `post-library-seat` | `social` | `华工帮室友找对象（女生）` | `室友本人` | `105` | `9` |
| `post-service-print` | `service` | `在华工，风也替我们慢下来` | `我生活你主演` | `286` | `12` |

默认评论按 `post_id` 归属到上述两条帖子，并包含主评论和一层回复。`post-library-seat` 下包含 `comment-matchmaking-*` 系列评论；`post-service-print` 下包含 `comment-service-print-*` 系列评论，以及本地演示中追加的 `comment-844f8f29f073403b`。当前默认种子不再包含 `post-dorm-repair` 宿舍报修帖子及其评论。

种子规则：

- 以 `post_id` 判断是否为同一条示例帖；标题变化也会被视为同一 `post_id` 的字段更新。
- 同一 `post_id` 已存在时，会比较 `board`、`title`、`content`、`author_name`、`created_at`、`like_count`、`comment_count`，任一字段变化都会用种子文件刷新帖子基础数据。
- 刷新帖子基础数据不会重灌评论、点赞或行为埋点，避免覆盖运行期互动。
- 演示评论只会为本次新插入的种子帖子写入；如果帖子只是被刷新，不会补写或替换该帖的演示评论。
- 插入种子评论时会按 `post_id` 和 `parent_comment_id` 建立归属关系，确保默认评论挂到对应种子帖子下。

## 推荐流水线适配

推荐端点依赖 `get_reco_pipeline()`。该依赖按 `PostStore` 实例 ID 缓存在线推荐流水线，并用锁避免并发首请求重复构建缓存。`POST /posts` 和 `DELETE /posts/{post_id}` 成功后会调用缓存失效逻辑，让下一次推荐请求按最新帖子库重建流水线。

`build_online_pipeline()` 的实际行为：

1. 用 `PostStoreRepository` 把 `PostStore` 适配成推荐核心需要的 `PostRepository`。
2. 尝试构造 `OnlineVectorRecall`：
   - 模型路径取 `RECO_BGE_MODEL_PATH`，否则取 `settings.embedding_model`。
   - 只有本地路径存在时才启用，避免请求时联网下载模型。
   - 用户向量来自 `logs/query_log.jsonl` 中同一 `user_id` 最近 20 条 `question`，以及 `read`、`comment_open`、`like` 行为对应的帖子文本；搜索日志会在当前用户下一次推荐请求时按需刷新，不需要重启后端。
   - 帖子向量来自 `title + content`。
3. 无法构造向量召回时，自动降级到 `OnlinePopularityRecall`。
4. 总是加入热度 / 新鲜度兜底召回。
5. `OnlineBehaviorRepository` 从 `post_events` 读取 `read`、`comment_open`、`like` 帖子集合，推荐时过滤这些已消费帖子；`impression` 仅用于曝光记录，不过滤。
6. 本地调试可在推荐接口传 `disable_consumed_filter=true`，只关闭已消费帖子过滤，仍保留去重、板块配额和 `top_k` 截断。

`sort=hot` 不走个性化推荐流水线，而是读取帖子库做全局热门排序。热度分数为 `like_count * 3 + read_count * 2 + comment_count * 4`，同分时依次按点赞数、评论数、发布时间和帖子 ID 稳定排序。

`RecommendationPipeline` 使用默认权重：

| 信号 | 权重 | 推荐理由 |
| --- | --- | --- |
| `vector` | `1.0` | `根据你的搜索与阅读兴趣推荐` |
| `popularity` | `0.3` | `近期热门` |
| `freshness` | `0.1` | `最新发布` |

在线流水线设置 `max_per_board=3`，避免单个板块占满推荐列表。

## 前端调用链

帖子页入口是 `frontend/src/pages/PostsPage.tsx`：

- 页面加载时调用 `fetchRecommendations(baseUrl, { userId, limit: 10, scene: "feed", sort: "recommended" })`。
- 点击“热门”帖子 tab 后调用同一接口并传 `sort: "hot"`，由后端按点赞、阅读全文和评论的加权热度倒序返回。
- 点击“最新”帖子 tab 后调用同一接口并传 `sort: "latest"`，由后端按帖子发布时间倒序返回。
- 打开“显示已读/互动过的帖子”开关后，推荐 tab 会传 `disableConsumedFilter: true`，接口请求带 `disable_consumed_filter=true`，用于本地调试已消费过滤前后的推荐结果。
- “显示已读/互动过的帖子”开关只在推荐 tab 生效；热门和最新 tab 会禁用该开关，且请求不带 `disable_consumed_filter=true`。
- 推荐列表加载成功后批量上报 `impression`；点击“阅读全文”上报 `read`；展开评论区上报 `comment_open`；点赞成功后上报 `like`。
- 请求失败时展示错误提示，不回退到前端假数据。
- 推荐流状态中保存 `baseUrl` 和 `userId`；当设置页修改后端地址或用户标识时，旧请求结果不会错误覆盖新状态。
- 卡片头部展示作者和 `created_at` 发布时间，前端按 `Asia/Shanghai` 格式化为年月日时分秒。
- 帖子标题只作为文本展示，不跳转详情页。
- 帖子正文按用户输入保留换行展示；正文过长时先展示预览，点击“阅读全文”只展开当前卡片正文。
- 点击评论后按需加载该帖评论区；评论区支持默认 / 最新排序、发表评论、回复、评论点赞和收起。
- 点赞、评论数、`liked_by_me` 等用户态会在前端本地状态中按接口返回值同步更新。
- “发布提问”打开非全屏发布子界面，发布成功后把新帖插入当前信息流顶部。
- 右侧推荐关注当前是静态占位。

前端 API 封装：

| 函数 | 接口 |
| --- | --- |
| `fetchRecommendations()` | `GET /reco/recommendations` |
| `setPostLiked()` | `POST / DELETE /posts/{post_id}/like` |
| `fetchPostComments()` | `GET /posts/{post_id}/comments` |
| `createPostComment()` | `POST /posts/{post_id}/comments` |
| `setPostCommentLiked()` | `POST / DELETE /posts/{post_id}/comments/{comment_id}/like` |
| `trackPostEvents()` | `POST /posts/events` |

## 测试覆盖

后端测试重点：

- `tests/test_posts_api.py` 验证详情、种子数据、ID 冲突、帖子点赞幂等、评论列表、评论数口径、排序、发评论、回复层级限制、评论点赞幂等、行为埋点和错误码。
- `tests/test_reco_api.py` 验证推荐接口字段契约、匿名用户、`limit` 校验、空库种子注入和在线流水线接入。
- `tests/test_reco_pipeline.py`、`tests/test_reco_ranking.py`、`tests/test_reco_online.py` 等验证推荐核心与帖子后端解耦后的召回、排序、行为过滤和重排行为。

前端测试重点：

- `frontend/src/api/postsApi.test.ts` 验证帖子互动和埋点接口使用正确 URL、查询参数、HTTP 方法和请求体。
- `frontend/src/pages/PostsPage.test.tsx` 验证帖子页渲染、错误状态、互动流程、帖子正文换行展示样式和关键行为埋点。

推荐验证命令：

```bash
pytest tests/test_posts_api.py tests/test_reco_api.py tests/test_reco_pipeline.py
cd frontend && npm run test -- postsApi PostsPage
```

如果改动接口字段或前端联调行为，还需要同步运行：

```bash
pytest
cd frontend && npm run test
cd frontend && npm run lint
cd frontend && npm run build
```

## 已知边界

- 当前发布入口已接入真实发帖接口，但尚未支持帖子编辑、草稿、图片附件和审核流程。
- 行为埋点已覆盖曝光、阅读全文、评论展开和点赞成功；尚未记录停留时长、分享、评论发布等更细粒度信号。
- 没有真实用户资料表，评论作者名临时使用 `user_id` 派生。
- 没有后台审核、删除、编辑、分页加载评论等管理能力。
- `posts.comment_count` 字段会随写入自增，但公开读取以评论表实时计数为准；维护时应避免只看表字段判断真实评论数。
- 向量召回只在本地模型路径存在时启用；否则走热度 / 新鲜度兜底，避免运行期联网下载模型。
