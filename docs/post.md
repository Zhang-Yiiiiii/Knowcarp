# 帖子 Post 模块说明

## 文档目的

本文档说明 KnowCarp 当前帖子模块的真实实现状态，主要面向后端、前端和联调开发。事实来源以代码为准，重点覆盖帖子发布、信息流、单帖详情、删除、点赞、评论、回复、评论点赞、推荐适配、消息通知联动和前端调用链。

帖子模块当前仍是 MVP：已有 SQLite 最小帖子库、用户发帖、作者删除、互动接口、推荐行为埋点和完整的消息通知联动，可以支撑前端 `/posts` 页面联调；尚未实现管理后台和完整个性化行为闭环。

## 代码入口

| 位置 | 职责 |
| --- | --- |
| `backend/app/api/endpoints/recommendations.py` | 暴露 `GET /reco/recommendations`，返回帖子信息流。 |
| `backend/app/api/endpoints/posts.py` | 暴露帖子发布、单帖详情、作者删除、已赞/我的发布帖子列表、帖子点赞、评论、回复、评论点赞和行为埋点接口。 |
| `backend/app/api/endpoints/collect.py` | 暴露帖子收藏、取消收藏、收藏列表和收藏状态查询四个认证端点。 |
| `backend/app/persistence/post_store.py` | SQLite 持久化层，管理帖子、作者用户标识、点赞、评论、行为埋点，并从种子文件读取本地演示数据。 |
| `backend/app/persistence/collect_store.py` | 收藏持久层：`user_collect` 表管理、收藏状态查询、分页列表和帖子 `collect_count` 计数同步。 |
| `backend/app/models/schemas.py` | 帖子和推荐接口的 Pydantic 请求 / 响应模型。 |
| `backend/app/reco/online.py` | 把真实帖子库适配到推荐流水线，提供向量召回和热度兜底。 |
| `backend/app/reco/pipeline.py` | 推荐流水线：多路召回、加权排序、重排过滤、生成推荐理由。 |
| `frontend/src/api/chatApi.ts` | `fetchRecommendations` 封装推荐信息流请求。 |
| `frontend/src/api/postsApi.ts` | 封装帖子发布、删除、点赞、收藏、已赞/收藏帖子查询、评论读取、评论发布和评论点赞请求。 |
| `frontend/src/pages/PostsPage.tsx` | 帖子页主界面，加载推荐/热门/最新/已赞/已收藏/我的发布流，支持发布、删除、正文和评论展开，帖子卡片展示板块标签。 |
| `frontend/src/features/posts/` | 帖子操作栏、评论区和占位弹窗组件。 |
| `backend/app/persistence/notification_store.py` | 通知持久层：建表自愈、创建通知、查询列表、已读标记和 24h 同类型去重。 |
| `backend/app/api/endpoints/notifications.py` | 暴露通知列表、未读计数、单条已读和全部已读四个认证端点。 |
| `frontend/src/api/notificationsApi.ts` | 封装通知 API 请求，显式接收 token 参数。 |
| `frontend/src/components/NotificationBell.tsx` | 顶部导航栏通知铃铛组件，展示未读徽章和下拉列表。 |
| `frontend/src/pages/NotificationPage.tsx` | 通知列表页，支持类型筛选、标记已读和跳转帖子。 |
| `frontend/src/pages/SettingsPage.tsx` | 设置页内置通知类型开关（点赞/收藏/评论）。 |
| `frontend/src/features/notifications/` | 通知状态管理（notificationStore、useNotifications）和类型定义。 |
| `tests/test_posts_api.py` | 后端帖子接口和持久化行为测试。 |
| `tests/test_reco_api.py` | 推荐接口契约和在线流水线接入测试。 |
| `frontend/src/api/postsApi.test.ts` | 前端帖子 API 封装测试。 |

## 后端接口

各 Tab 对应的接口与分页参数一览：

| Tab | 接口 | 默认条数 | 单次最大条数 | 分页方式 |
| --- | --- | --- | --- | --- |
| 推荐 | `GET /reco/recommendations?sort=recommended` | `limit=10` | `50` | 一次性，不翻页 |
| 热门 | `GET /reco/recommendations?sort=hot` | `limit=10` | `50` | 一次性，不翻页 |
| 最新 | `GET /reco/recommendations?sort=latest` | `limit=10` | `50` | 一次性，不翻页 |
| 已赞 | `GET /posts/liked` | `page_size=20` | `100` | `page` + `page_size` 翻页 |
| 已收藏 | `GET /collect/collections` | `page_size=20` | `100` | `page` + `page_size` 翻页 |
| 我的 | `GET /posts/mine` | `page_size=20` | `100` | `page` + `page_size` 翻页 |

> **推荐/热门/最新**：使用 `limit` 控制返回数量，一次性加载，前端不提供翻页。
> **已赞/已收藏/我的**：使用 `page`（页号，从 1 开始）+ `page_size`（每页条数，最大 100）分页。总页数取决于用户实际拥有的帖子/点赞/收藏数量，没有固定上限——例如有 300 条已赞、每页 20 条，则可翻 15 页。

### 推荐信息流

`GET /reco/recommendations?user_id=<user_id>&limit=10&scene=feed&sort=recommended`

- `user_id` 可选；缺省时推荐流水线使用 `"anonymous"`，帖子用户态读取时不带用户 ID，因此 `liked_by_me=false`。
- `limit` 默认 `10`，FastAPI 校验范围为 `1` 到 `50`。
- `scene` 当前只接受 `feed`，端点内部暂时丢弃该参数，保留给后续场景扩展。
- `sort` 默认 `recommended`；`recommended` 调用 `RecommendationPipeline.recommend()` 得到推荐 ID、标题、板块、分数和理由，再用 `PostStore.get_post()` 补齐正文、作者、点赞数、评论数、当前用户点赞状态和发布时间。
- `sort=hot` 直接调用 `PostStore.list_hot_posts()`，按 `like_count * 3 + read_count * 2 + comment_count * 4 + collect_count * 5` 返回全局热门帖子，推荐理由为”热门互动”；`read_count` 来自 `post_events` 中的 `read` 行为，`comment_count` 使用评论表实时派生。
- `sort=latest` 直接调用 `PostStore.list_posts()`，按 `created_at DESC, like_count DESC, post_id ASC` 返回真实帖子库中的最新帖子，推荐理由为“最新发布”。
- `disable_consumed_filter` 默认 `false`；仅用于本地开发调试推荐效果，设为 `true` 时 `recommended` 流不再过滤 `read`、`comment_open`、`like` 标记过的已消费帖子。该参数不影响 `sort=hot` 和 `sort=latest`。前端推荐 tab 始终传 `disable_consumed_filter=true`（不再提供 UI 开关），推荐流已消费过滤固定关闭。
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
| `collect_count` | 帖子收藏数。 |
| `liked_by_me` | 当前用户是否已点赞。 |
| `collected_by_me` | 当前用户是否已收藏。 |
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
- 详情响应由 `PostDetailResponse` 定义，包含 `post_id`、`title`、`board`、`content`、`author_name`、`author_user_id`、`created_at`、`like_count`、`comment_count`、`collect_count`、`liked_by_me`、`collected_by_me`。

### 删除帖子

`DELETE /posts/{post_id}?user_id=<user_id>`

- `user_id` 必填，长度为 `1` 到 `100`。
- 只有帖子行里的 `author_user_id` 与当前 `user_id` 一致时允许删除。
- 删除成功返回 `204 No Content`。
- 未找到帖子时返回 `404`，错误信息为“帖子不存在。”。
- 非作者删除时返回 `403`，错误信息为“只能删除自己发布的帖子。”。
- 删除采用物理删除；`post_likes`、`post_comments`、`post_comment_likes` 和 `post_events` 通过外键级联清理。
- 前端只对自己的帖子展示删除菜单按钮，后端仍是权限最终校验点。

### 帖子点赞

`POST /posts/{post_id}/like?user_id=<user_id>`

`DELETE /posts/{post_id}/like?user_id=<user_id>`

- `user_id` 必填，长度为 `1` 到 `100`；缺失时 FastAPI 返回 `422`。
- 点赞和取消点赞都按 `(post_id, user_id)` 幂等处理。
- 重复点赞不会重复增加 `like_count`；重复取消点赞不会继续减少计数。
- 未找到帖子时返回 `404`。

响应由 `PostInteractionResponse` 定义，返回最新 `post_id`、`like_count`、`comment_count`、`collect_count`、`liked_by_me`、`collected_by_me`。

点赞成功后还会触发通知钩子 `_try_notify_like`：向帖子作者发送一条 `type=like` 的通知，标题格式为 `{sender_nickname} 赞了你的帖子`。自己给自己点赞不会生成通知。通知创建失败不影响点赞主流程。

`GET /posts/liked?page=1&page_size=20` — 查看已赞帖子（需 JWT 认证，分页）

- 按 `post_likes.created_at` 倒序返回当前用户点赞过的帖子。
- 响应体与推荐信息流一致（`RecommendationResponse`），每项 `liked_by_me` 恒为 `true`，`collected_by_me` 通过 LEFT JOIN `user_collect` 实时派生。
- `reason` 统一为 `"已赞"`，`reco_score` 为 `0.0`。
- 后端通过 `PostStore.list_liked_posts()` 查询，复用 `_row_to_post()` 行转换逻辑。

### 我的发布

`GET /posts/mine?page=1&page_size=20` — 查看自己发布的帖子（需 JWT 认证，分页）

- 按 `posts.created_at` 倒序返回当前用户自己发布的帖子（仅 `status='published'`）。
- 响应体与推荐信息流一致（`RecommendationResponse`），每项 `reason` 统一为 `"我的发布"`，`reco_score` 为 `0.0`。
- `liked_by_me`、`collected_by_me` 和 `ingested`（是否已入库）字段实时派生。
- 后端通过 `PostStore.list_user_posts()` 查询，复用 `_row_to_post()` 行转换逻辑。
- 前端通过独立的"我的"tab调用 `fetchMyPosts()`。

### 帖子收藏

`POST /collect/{post_id}` — 收藏帖子（需 JWT 认证）

`DELETE /collect/{post_id}` — 取消收藏（需 JWT 认证）

- 收藏和取消收藏都按 `(user_id, post_id)` 幂等处理。
- 重复收藏不会重复增加 `collect_count`；重复取消收藏不会继续减少计数。
- 收藏成功返回 `{"ok": true, "collect_count": <int>, "collected_by_me": true}`；取消收藏返回 `{"ok": true, "collect_count": <int>, "collected_by_me": false}`。
- 未找到帖子时不报错，返回 `collect_count=0`。

`GET /collect/{post_id}/status` — 检查收藏状态（需 JWT 认证）

- 响应：`{"is_collected": bool}`。

`GET /collect/collections?page=1&page_size=20` — 我的收藏列表（需 JWT 认证，分页）

- 响应体与推荐信息流一致（`RecommendationResponse`），返回收藏帖子的完整详情（含 `content`、`like_count`、`comment_count`、`collect_count`、`liked_by_me`、`collected_by_me`、`author_name` 等全部字段）。
- 按 `user_collect.created_at` 倒序排列。后端通过 `PostStore.list_collected_posts()` 查询。

收藏成功后还会触发通知钩子 `_try_notify_collect`：向帖子作者发送一条 `type=collect` 的通知，标题格式为 `{sender_nickname} 收藏了你的帖子`。自己收藏自己帖子不会生成通知。通知创建失败不影响收藏主流程。

`collect_count` 也会参与热门排序：`sort=hot` 的热度公式包含 `collect_count * 5`，权重在四个因子中最高，反映收藏行为的强信号价值。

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

评论/回复成功后还会触发通知钩子 `_try_notify_comment`：
- 主评论（`parent_comment_id=null`）：向帖子作者发送 `type=comment` 通知，标题格式为 `{sender_nickname} 评论了你的帖子`。
- 回复（`parent_comment_id` 指向主评论）：向被回复评论的作者发送 `type=comment` 通知，标题格式为 `{sender_nickname} 回复了你的评论`。
- 自己评论自己帖子或自己回复自己评论不会生成通知。
- 通知创建失败不影响评论主流程。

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
| `collect_count` | `posts.collect_count` | 帖子收藏数，收藏 / 取消收藏时同步增减。 |
| `comment_count` | 实时派生 | 公开接口以评论表实时统计为准，口径为主评论 + 一层回复总数。 |
| `liked_by_me` | 实时派生 | 当前请求用户是否已点赞；只有请求传入 `user_id` 时才可能为 `true`。 |
| `collected_by_me` | 实时派生 | 当前请求用户是否已收藏；只有请求传入 `user_id` 时才可能为 `true`。 |

说明：

- `reco_score` 和 `reason` 不是帖子基础字段，而是推荐接口为了展示排序结果补充的字段。
- `sort=hot` 的热度分数不落库，接口请求时按 `like_count * 3 + read_count * 2 + comment_count * 4 + collect_count * 5` 实时计算。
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

- `posts`：每条帖子包含 `post_id`、`board`、`title`、`content`、`author_name`、`created_at`、`like_count`、`comment_count`、`user_id`（可选，null 或正整数，用于关联种子数据到真实用户账户）。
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
- 同一 `post_id` 已存在时，会比较 `board`、`title`、`content`、`author_name`、`created_at`、`like_count`、`comment_count`、`user_id`，任一字段变化都会用种子文件刷新帖子基础数据。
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
6. 推荐流默认对已登录用户排除自己发布的帖子（`author_user_id == user_id` 的帖子不进入推荐结果）。本地调试可在推荐接口传 `disable_consumed_filter=true`，只关闭已消费帖子过滤，仍保留去重、板块配额和 `top_k` 截断。前端推荐 tab 始终传 `disable_consumed_filter=true`（不再提供 UI 开关），已消费过滤固定关闭。

### 热门排序规则详解

`sort=hot` 不走个性化推荐流水线，直接对帖子库做全局加权热度排序，所有用户看到相同的热门列表。

#### 热度分计算公式

```sql
hot_score = like_count × 3 + read_count × 2 + comment_count × 4 + collect_count × 5
```

| 因子 | 权重 | 数据来源 | 说明 |
| --- | --- | --- | --- |
| `like_count` | `× 3` | `posts.like_count`（落库字段，点赞/取消点赞时实时增减） | 帖子获得的点赞总数 |
| `read_count` | `× 2` | `SELECT COUNT(*) FROM post_events WHERE post_id=? AND event_type='read'`（每次请求实时子查询） | 用户点击"阅读全文"的行为次数 |
| `comment_count` | `× 4` | `SELECT COUNT(*) FROM post_comments WHERE post_id=?`（每次请求实时子查询） | 主评论 + 一层回复总数 |
| `collect_count` | `× 5` | `posts.collect_count`（落库字段，收藏/取消收藏时实时增减） | 帖子被收藏的总次数 |

权重设计意图：
- 收藏权重最高（×5）：收藏是用户主动保存行为，信号最强，代表内容有长期参考价值。
- 评论权重次之（×4）：评论是深度参与行为，最能代表帖子的话题价值。
- 点赞权重第三（×3）：点赞是轻量认同信号，量级通常高于评论。
- 阅读权重最低（×2）：阅读是浅层曝光行为，但能反映标题吸引力。

#### 排序规则

按以下字段依次降序排列，确保每次请求结果稳定：

```
ORDER BY hot_score DESC,      -- 热度总分
         like_count DESC,      -- 点赞数
         comment_count DESC,   -- 评论数
         created_at DESC,      -- 发布时间（新帖优先）
         post_id ASC           -- 帖子 ID
```

同热度分时，优先展示点赞多的帖子；点赞也相同时，优先评论多的；再相同优先新帖；最终以 post_id 兜底保证确定性。

#### 用户态字段

热门查询仍会关联 `post_likes` 表，按请求 `user_id` 计算 `liked_by_me`，因此同一热门列表对已登录用户能正确展示点赞状态。

#### 与推荐流的区别

| 维度 | `sort=recommended` | `sort=hot` |
| --- | --- | --- |
| 个性化 | 是，用户向量 + 行为过滤 | 否，全局统一 |
| 排序依据 | 多信号加权（vector/popularity/freshness） | 单公式（like×3 + read×2 + comment×4 + collect×5） |
| 已消费过滤 | 默认过滤 read/comment_open/like 帖子 | 不过滤 |
| 板块配额 | 每板块最多 3 篇 | 无限制 |
| 缓存 | 流水线实例级缓存，发帖/删帖后失效 | 无缓存，每次实时查询 |
| 适用场景 | 登录用户个性化信息流 | 全局热门榜单、匿名用户兜底 |

`RecommendationPipeline` 使用默认权重：

| 信号 | 权重 | 推荐理由 |
| --- | --- | --- |
| `vector` | `1.0` | `根据你的搜索与阅读兴趣推荐` |
| `popularity` | `0.3` | `近期热门` |
| `freshness` | `0.1` | `最新发布` |

在线流水线设置 `max_per_board=3`，避免单个板块占满推荐列表。

### 推荐算法规则详解

`sort=recommended` 走完整的三段式推荐流水线：**多路召回 → 加权排序 → 重排过滤**。以下按流水线顺序说明每一步的具体规则。

#### 第一步：多路召回（`pipeline.py:_collect_candidates`）

每一路召回器按 key（信号名）产出有序候选列表，候选在该路的名次转换为信号分：

```
信号分 = 1.0 - (名次 / recall_top_n)
```

其中 `recall_top_n=50`，名次从 0 开始。越靠前（名次越小）的候选信号分越高，最高为 1.0。

**向量召回（vector）**——仅当本地 BGE 模型路径存在时启用：

1. 帖子向量：对每篇帖子的 `title + content` 用冻结 BGE 模型编码，L2 归一化。
2. 用户向量：从 `logs/query_log.jsonl` 读取同一 `user_id` 最近 20 条 `question`，加上该用户 `read`、`comment_open`、`like` 行为对应的帖子文本，全部编码后等权平均，L2 归一化。用户向量在每次推荐请求时按需刷新（通过日志文件 mtime/size 和行为集合的轻量指纹判断是否需要重算）。
3. 召回：用户向量与全部帖子向量做点积（L2 归一化后点积即余弦相似度），取 top-N。
4. 若无法加载本地模型，该路自动跳过，不阻塞推荐。

**热度召回（popularity）**——始终启用：

- 按 `PostStore.list_posts()` 的顺序（`created_at DESC, like_count DESC, post_id ASC`）取前 N 个帖子作为热度候选。

**新鲜度信号（freshness）**——不是独立召回路，而是在候选收集阶段为每个候选统一附加：

```
freshness = post.created_at / max_created_at
```

其中 `max_created_at` 是全部帖子中最大的 `created_at` 时间戳。帖子越新，新鲜度信号越高，最高为 1.0。

#### 第二步：加权排序（`ranking.py:WeightedScorer`）

每个候选携带多路信号分（如 `vector`、`popularity`、`freshness`），按默认权重线性加权求和：

| 信号 | 权重 | 说明 |
| --- | --- | --- |
| `vector` | `1.0` | 向量语义相似度，是个性化推荐的核心信号 |
| `popularity` | `0.3` | 全局热度排序，提供冷启动和质量兜底 |
| `freshness` | `0.1` | 发布时间新鲜度，让新帖子有曝光机会 |

```
最终分 = 1.0 × vector分 + 0.3 × popularity分 + 0.1 × freshness分
```

若某路召回未启用（如向量召回降级），该信号分为 0，不影响总分。排序按（最终分降序，post_id 升序）稳定排列。

#### 第三步：重排过滤（`rerank.py:rerank`）

按以下顺序依次处理：

1. **去重**：按 `post_id` 去重，保留分数更高的那个。
2. **过滤已消费**：排除当前用户已 `read`、`comment_open`、`like` 的帖子。`impression` 曝光仅记录，不参与过滤。传 `disable_consumed_filter=true` 可跳过此步。
3. **板块配额**：每个板块（`board`）最多保留 `max_per_board` 篇（在线流水线设置为 3），保持分数降序。
4. **截断 top_k**：取前 `top_k` 条（即请求的 `limit`）。

#### 第四步：推荐理由生成（`pipeline.py:_reason`）

对每条最终推荐，计算各信号的加权贡献值 = 信号权重 × 信号分，取贡献最大的信号：

| 贡献最大信号 | 推荐理由 |
| --- | --- |
| `vector` | `根据你的搜索与阅读兴趣推荐` |
| `popularity` | `近期热门` |
| `freshness` | `最新发布` |

若无任何信号贡献，兜底为 `为你推荐`。

#### 排序模式对比

| 模式 | 排序规则 | 推荐理由 | 已消费过滤 |
| --- | --- | --- | --- |
| `recommended` | 三段式流水线（召回→排序→重排） | 按最大贡献信号动态生成 | 默认开启，可关闭 |
| `hot` | `like_count × 3 + read_count × 2 + comment_count × 4` 降序，同分按点赞数→评论数→发布时间→post_id | `热门互动` | 不适用 |
| `latest` | `created_at DESC, like_count DESC, post_id ASC` | `最新发布` | 不适用 |

`read_count` 来自 `post_events` 中 `event_type='read'` 的行为计数；`comment_count` 使用评论表实时派生。

#### 缓存与失效

- 在线推荐流水线按 `PostStore` 实例 ID 缓存，用锁避免并发首请求重复构建。
- 用户发布帖子（`POST /posts`）或删除帖子（`DELETE /posts/{post_id}`）成功后，后端清空流水线缓存；下一次 `recommended` 请求按最新帖子库重建。
- 用户向量在每次推荐请求时按需刷新（通过日志文件指纹判断），不需要重启后端。

## 前端调用链

帖子页入口是 `frontend/src/pages/PostsPage.tsx`：

- 页面加载时调用 `fetchRecommendations(baseUrl, { userId, limit: 10, scene: “feed”, sort: “recommended” })`。
- 点击”热门”帖子 tab 后调用同一接口并传 `sort: “hot”`，由后端按点赞、阅读全文和评论的加权热度倒序返回。
- 点击”最新”帖子 tab 后调用同一接口并传 `sort: “latest”`，由后端按帖子发布时间倒序返回。
- 已登录用户额外展示”赞过””收藏””我的”三个 tab：已赞/已收藏 tab 分别调用 `fetchLikedPosts`/`fetchCollectedPosts`；”我的”tab 调用 `fetchMyPosts`，返回当前用户自己发布的帖子（按发布时间倒序）。
- 推荐 tab 始终传 `disableConsumedFilter: true`，接口请求带 `disable_consumed_filter=true`，即推荐流不再过滤已读/互动过的帖子。已消费过滤开关的 UI 已移除。
- 推荐列表加载成功后批量上报 `impression`；点击”阅读全文”上报 `read`；展开评论区上报 `comment_open`；点赞成功后上报 `like`。
- 请求失败时展示错误提示，不回退到前端假数据。
- 推荐流状态中保存 `baseUrl` 和 `userId`；当设置页修改后端地址或用户标识时，旧请求结果不会错误覆盖新状态。
- 卡片头部展示作者、板块标签（通过 `getBoardLabel()` 将板块 key 映射为中文标签如”综合””宿舍”）和 `created_at` 发布时间，前端按 `Asia/Shanghai` 格式化为年月日时分秒。
- 帖子标题只作为文本展示，不跳转详情页。
- 帖子正文按用户输入保留换行展示；正文过长（超过 54 个字符）时先展示预览，点击”阅读全文”只展开当前卡片正文。
- 点击评论后按需加载该帖评论区；评论区支持默认 / 最新排序、发表评论、回复、评论点赞和收起。
- 点赞、评论数、`liked_by_me` 等用户态会在前端本地状态中按接口返回值同步更新。
- “发布提问”打开非全屏发布子界面，发布成功后把新帖插入当前信息流顶部。
- 帖子区水平居中展示（最大宽度 880px）。
- 未登录时：点赞按钮点击跳转登录页；发布按钮显示”登录后发布”并跳转登录；评论区可展开查看但输入框禁用并提示”登录后参与讨论”。
- 顶部导航栏的 `NotificationBell` 铃铛组件在登录后显示未读通知徽章，点击展示最近通知下拉列表。

前端 API 封装：

| 函数 | 接口 |
| --- | --- |
| `fetchRecommendations()` | `GET /reco/recommendations` |
| `fetchLikedPosts()` | `GET /posts/liked` |
| `fetchMyPosts()` | `GET /posts/mine` |
| `fetchCollectedPosts()` | `GET /collect/collections` |
| `setPostLiked()` | `POST / DELETE /posts/{post_id}/like` |
| `fetchPostComments()` | `GET /posts/{post_id}/comments` |
| `createPostComment()` | `POST /posts/{post_id}/comments` |
| `setPostCommentLiked()` | `POST / DELETE /posts/{post_id}/comments/{comment_id}/like` |
| `trackPostEvents()` | `POST /posts/events` |

## 消息通知联动

帖子模块的点赞和评论互动会触发消息通知，形成完整的互动→通知→查看闭环。本节聚焦帖子与通知的联动行为。

### 通知触发点

| 互动 | 触发端点 | 通知接收者 | 通知类型 | 标题格式 |
| --- | --- | --- | --- | --- |
| 点赞帖子 | `POST /posts/{post_id}/like` | 帖子作者 | `like` | `{sender} 赞了你的帖子` |
| 主评论帖子 | `POST /posts/{post_id}/comments`（无 parent） | 帖子作者 | `comment` | `{sender} 评论了你的帖子` |
| 回复评论 | `POST /posts/{post_id}/comments`（有 parent） | 被回复评论作者 | `comment` | `{sender} 回复了你的评论` |

### 通知去重规则

- `like` 类型：同一 sender 对同一 post 的点赞通知，24h 内重复点赞只更新 `created_at` 时间戳，不产生新通知。
- `comment` 类型：每条评论/回复独立生成通知，不去重。
- 通知是只增不改的日志表，取消点赞（unlike）不会删除已生成的通知。

### 通知表结构

通知存储在 `notifications` 表中（`backend/app/persistence/notification_store.py`），位于同一业务库 `data/state/knowcarp.sqlite3`：

| 列 | 类型 | 说明 |
| --- | --- | --- |
| `id` | INTEGER PK | 通知唯一标识 |
| `recipient_user_id` | INTEGER | 接收通知的用户 ID |
| `sender_user_id` | INTEGER | 触发通知的用户 ID（0 = 系统） |
| `type` | TEXT | `like` / `collect` / `comment` / `system` |
| `post_id` | TEXT | 关联帖子 ID（like/comment 必填） |
| `comment_id` | TEXT | 关联评论 ID（comment 类型选填） |
| `title` | TEXT | 通知标题 |
| `content` | TEXT | 通知正文摘要 |
| `is_read` | INTEGER | 0 = 未读，1 = 已读 |
| `created_at` | TEXT | 创建时间 |

### 通知 API

| 方法 | 路径 | 认证 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/notifications` | JWT 必选 | 通知列表，支持 `type` 过滤和 `page`/`page_size` 分页 |
| `GET` | `/notifications/unread-count` | JWT 必选 | 当前用户未读通知数量 |
| `POST` | `/notifications/{id}/read` | JWT 必选 | 标记单条已读（只能操作自己的通知） |
| `POST` | `/notifications/read-all` | JWT 必选 | 标记全部已读，可选 `type` 过滤 |

### 创建通知的容错设计

通知创建在 API 端点层（而非 store 层）完成，遵循以下原则：

- 通知钩子（`_try_notify_like`、`_try_notify_comment`）包裹在 `try/except` 中，任何异常都会被静默吞掉。
- 通知创建失败不会影响点赞、评论等主互动的成功返回。
- `sender_user_id == recipient_user_id` 时跳过（自己互动不通知）。

### 前端通知流

```
useNotifications()                    # 从 useAuth 取 token
  ├─ 未登录 → 空列表，unreadCount=0  # 铃铛隐藏
  ├─ 已登录 → GET /notifications     # 带 Authorization header
  ├─ unreadCount → GET /notifications/unread-count
  ├─ markAsRead(id) → POST /notifications/{id}/read
  └─ markAllRead() → POST /notifications/read-all
```

- 前端每 1 秒轮询 `GET /notifications/unread-count`，未读数变化时自动刷新通知列表。
- 全部已读操作进行中时跳过轮询，避免乐观更新被后端旧数据覆盖。
- `NotificationBell` 组件从 `useNotifications` 读取 `unreadCount`，显示未读徽章。
- 点击铃铛展示最近通知下拉列表；点击通知标记已读并跳转到对应帖子。
- `NotificationPage` 支持按类型筛选（点赞/收藏/评论/系统），分页加载。
- 通知类型开关（点赞/收藏/评论）已内联到设置页（`SettingsPage`），用户可直接在设置页切换各类型通知的推送偏好，无需进入独立子页面。

## 测试覆盖

后端测试重点：

- `tests/test_posts_api.py` 验证详情、种子数据、ID 冲突、帖子点赞幂等、评论列表、评论数口径、排序、发评论、回复层级限制、评论点赞幂等、行为埋点、通知钩子和错误码。
- `tests/test_reco_api.py` 验证推荐接口字段契约、匿名用户、`limit` 校验、空库种子注入和在线流水线接入。
- `tests/test_reco_pipeline.py`、`tests/test_reco_ranking.py`、`tests/test_reco_online.py` 等验证推荐核心与帖子后端解耦后的召回、排序、行为过滤和重排行为。
- `tests/test_notification_store.py` 验证建表自愈、创建通知、24h 同类型去重、已读标记、全部已读、未读计数和分页。
- `tests/test_notification_api.py` 验证未认证 401、通知列表/过滤/分页、标记已读（无权 404）、全部已读和未读计数。

前端测试重点：

- `frontend/src/api/postsApi.test.ts` 验证帖子互动和埋点接口使用正确 URL、查询参数、HTTP 方法和请求体。
- `frontend/src/pages/PostsPage.test.tsx` 验证帖子页渲染、错误状态、互动流程、帖子正文换行展示样式、关键行为埋点和未登录 UX（点赞/发布/评论跳登录）。
- `frontend/src/features/notifications/notificationStore.test.ts` 验证通知 store 状态管理和 API 切换。

推荐验证命令：

```bash
pytest tests/test_posts_api.py tests/test_reco_api.py tests/test_reco_pipeline.py tests/test_notification_store.py tests/test_notification_api.py
cd frontend && npm run test -- postsApi PostsPage notifications notificationStore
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
- 帖子互动接口（点赞、评论、发帖、删帖）已迁移到 JWT 认证；读操作和推荐流继续支持游客模式。
- 评论作者名已通过 `user_id` 查询 `users` 表获取 `display_name` 或 `username`，不再是临时派生字符串。
- 没有后台审核、删除、编辑、分页加载评论等管理能力。
- `posts.comment_count` 字段会随写入自增，但公开读取以评论表实时计数为准；维护时应避免只看表字段判断真实评论数。
- 向量召回只在本地模型路径存在时启用；否则走热度 / 新鲜度兜底，避免运行期联网下载模型。
- 消息通知已完整实现：点赞和评论互动会触发通知，通知去重（24h 同类型）、已读标记和前端铃铛/列表/设置页均已就绪。
- 重复点赞：当前后端允许同一用户对同一帖子反复点赞（调用 `POST /posts/{post_id}/like` 不会报错），这是本地开发测试的便利设计。重复点赞不会重复增加 `like_count`（幂等），24h 内同类型通知也会去重（只更新 `created_at`），因此不影响正常使用。后期可考虑移除该宽松行为，改为返回明确的状态码或错误信息。
- 板块（`board`）展示：帖子卡片上**已展示板块标签**（通过 `getBoardLabel()` 将板块 key 映射为中文标签，如 `general`→"综合"、`dorm`→"宿舍"）。板块的用途：① 发布帖子时必选一个板块（前端提供 `general` 综合 / `social` 互助 / `dorm` 宿舍 / `service` 服务 / `library` 图书馆 五个选项）；② 推荐重排阶段通过板块配额（`max_per_board=3`）保证信息流多样性，避免单一板块霸榜。信息流仍**不支持按板块筛选**；板块偏好加权排序（设计稿 §4.4 的 `w2·板块偏好`）尚未实现。
