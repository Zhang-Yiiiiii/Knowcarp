# 用户数据库设计

> 状态：已实现 ｜ 分支：`feature/user-database-v2` ｜ 存储引擎：**SQLite**
>
> 完整用户中心 + 社交内容的数据模型。覆盖用户账户、个人资料、关注关系、帖子、评论、以及点赞/收藏/浏览/转发四种互动。
>
> **实现备注**：表名统一使用复数（`users`、`posts`、`comment_likes`），帖子/评论主键保持 TEXT 类型（兼容既有 API 契约）。

---

## 1. 设计原则

- **账户与资料分离**：`user` 存登录相关字段，`user_profile` 存展示/统计字段，一对一。
- **统计冗余**：`user_profile` 和 `post` 中的点赞数、收藏数等为冗余字段，写入互动记录时同步更新。代价是一致性风险，收益是展示 profile/帖子列表时无需 COUNT 子查询。
- **事务保证一致性**：互动写入与冗余字段更新必须在同一事务内完成。INSERT → +1 和 DELETE → -1 操作如不在事务内，崩溃或并发会导致计数永久偏移。
- **唯一约束防重**：所有互动表（点赞/收藏/转发）加 `UNIQUE(user_id, post_id)`，一人一帖仅一条记录。
- **浏览记录裁剪**：`user_view` 单用户仅保留最近 100 条，防止表无限膨胀。
- **软删除沿用**：user 不物理删除，通过 `status` 标记 `active` / `disabled`。
- **角色字符串编码**：`role` 使用 `'user'` / `'admin'`，与现有系统保持一致，可读性优于 0/1。

---

## 2. 表设计

### 2.1 users — 用户账户主表

系统的**身份证中心**。存登录账号、加密密码、角色、账号状态。所有操作都绑定 `user_id`，没有这张表就无法登录、无法区分权限。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `user_id` | INTEGER | PK, AUTOINCREMENT | 用户唯一标识 |
| `username` | TEXT | NOT NULL, UNIQUE | 登录用户名 |
| `password` | TEXT | NOT NULL | bcrypt 哈希 |
| `role` | TEXT | NOT NULL, CHECK(role IN ('user','admin')), DEFAULT 'user' | 用户角色 |
| `status` | TEXT | NOT NULL, CHECK(status IN ('active','disabled')), DEFAULT 'active' | 账户状态，禁用=软删除 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 注册时间 |
| `updated_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 最后修改时间 |
| `last_login_at` | TEXT | — | 最后登录时间 |

索引：`UNIQUE INDEX idx_users_username ON users(username)`

### 2.2 user_profile — 用户个人资料 + 统计

个人主页的数据来源。只存展示/统计数字（昵称、头像、总获赞、总被藏、发帖数、粉丝/关注数），**不存明细，只存数字**。与 `user` 一对一拆分，打开个人主页无需跨表 COUNT。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `user_id` | INTEGER | PK, FK→user.user_id | 一一对应 user 表 |
| `nickname` | TEXT | NOT NULL, DEFAULT '' | 对外展示名称 |
| `avatar` | TEXT | DEFAULT '' | 头像 URL |
| `bio` | TEXT | DEFAULT '' | 个人简介 |
| `like_num` | INTEGER | NOT NULL, DEFAULT 0 | 累计获赞数（所有帖子被赞总和） |
| `collect_num` | INTEGER | NOT NULL, DEFAULT 0 | 累计被收藏数（所有帖子被藏总和） |
| `post_count` | INTEGER | NOT NULL, DEFAULT 0 | 发帖总数 |
| `follow_count` | INTEGER | NOT NULL, DEFAULT 0 | 关注数（我关注了多少人） |
| `fan_count` | INTEGER | NOT NULL, DEFAULT 0 | 粉丝数（多少人关注了我） |
| `updated_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 最后更新时间 |

> **维护方式**：`like_num`、`collect_num`、`post_count`、`follow_count`、`fan_count` 为冗余聚合值。在 `user_like`/`user_collect`/`post`/`user_follow` 写入时同步 `+1` 或 `-1`。查询 profile 时直接读取，无需跨表 COUNT。

### 2.3 user_follow — 用户关注表

实现「关注 / 粉丝」功能。记录谁关注了谁、关注时间。通过 `user_id` 查"我的关注"，通过 `follow_user_id` 查"我的粉丝"，是论坛社交核心。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 记录 ID |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 关注者 |
| `follow_user_id` | INTEGER | NOT NULL, FK→user.user_id | 被关注者 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 关注时间 |

索引：`UNIQUE INDEX idx_follow_uid_fid ON user_follow(user_id, follow_user_id)`
索引：`INDEX idx_follow_fid ON user_follow(follow_user_id)` — 查询粉丝列表

### 2.4 posts — 帖子主表

论坛的内容核心。存帖子标题、正文、作者、板块，以及阅读数、点赞数、收藏数、转发数、评论数。**所有公开统计数字直接冗余在这里**，前端展示零延迟。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `post_id` | TEXT | PK | 帖子唯一标识（格式 `post-<uuid>`） |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 发帖作者 |
| `board` | TEXT | NOT NULL | 所属板块（应用层校验，前端 boards.tsx 定义枚举，不做数据库外键约束） |
| `title` | TEXT | NOT NULL | 帖子标题 |
| `content` | TEXT | NOT NULL | 帖子正文 |
| `view_count` | INTEGER | NOT NULL, DEFAULT 0 | 浏览量 |
| `like_count` | INTEGER | NOT NULL, DEFAULT 0 | 点赞数 |
| `collect_count` | INTEGER | NOT NULL, DEFAULT 0 | 收藏数 |
| `share_count` | INTEGER | NOT NULL, DEFAULT 0 | 转发数 |
| `comment_count` | INTEGER | NOT NULL, DEFAULT 0 | 评论数（主评论 + 一层回复） |
| `status` | TEXT | NOT NULL, CHECK(status IN ('published','deleted')), DEFAULT 'published' | 帖子状态 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 发布时间 |
| `updated_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 最后编辑时间 |

索引：`INDEX idx_posts_user ON post(user_id)`
索引：`INDEX idx_posts_board ON post(board)`
索引：`INDEX idx_posts_created ON post(created_at DESC)`

> **维护方式**：`like_count`、`collect_count`、`share_count`、`comment_count` 为冗余字段，在 `user_like`/`user_collect`/`user_share`/`post_comment` 写入时同步更新。`view_count` 在访问帖子详情时直接 +1（应用层做 5 分钟内同用户去重冷却，不依赖 `user_view` 表）。
>
> **展示 JOIN**：帖子列表/详情需展示作者昵称和头像，查询时 JOIN `user_profile` 获取 `nickname` 和 `avatar`。不在 post 表冗余作者信息，因为昵称/头像可变，冗余会导致不一致。SQLite 在校园规模下 JOIN 性能可接受。

### 2.5 post_comments — 帖子评论表

帖子下的所有评论。评论和帖子分离（一张帖子对应多条评论），支持主评论 + 一层回复（`parent_comment_id`），是互动核心。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `comment_id` | INTEGER | PK, AUTOINCREMENT | 评论唯一标识 |
| `post_id` | INTEGER | NOT NULL, FK→post.post_id | 所属帖子 |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 评论者 |
| `parent_comment_id` | INTEGER | FK→post_comment.comment_id | 被回复的评论，NULL=主评论 |
| `content` | TEXT | NOT NULL | 评论正文 |
| `like_count` | INTEGER | NOT NULL, DEFAULT 0 | 评论点赞数 |
| `status` | TEXT | NOT NULL, CHECK(status IN ('published','deleted')), DEFAULT 'published' | 评论状态 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 评论时间 |

索引：`INDEX idx_comments_post ON post_comment(post_id)`
索引：`INDEX idx_comments_parent ON post_comment(parent_comment_id)`

> **回复层级限制**：应用层约束 `parent_comment_id` 只能指向 `parent_comment_id IS NULL` 的记录，保证只有一层回复。

### 2.6 comment_likes — 评论点赞记录表

记录「我赞过哪条评论」。防重复点赞、支持 `liked_by_me` 判断。与 `post_comment.like_count` 冗余配合，独立解耦。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 记录 ID |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 点赞人 |
| `comment_id` | INTEGER | NOT NULL, FK→post_comment.comment_id | 被赞评论 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 点赞时间 |

索引：`UNIQUE INDEX idx_clike_uid_cid ON comment_like(user_id, comment_id)`
索引：`INDEX idx_clike_cid ON comment_like(comment_id)`

> **写入联动**：INSERT → post_comment.like_count +1。DELETE（取消点赞）→ -1。

### 2.7 post_likes — 用户点赞记录表

记录「我赞过哪些帖子」。防重复点赞、支持"我的点赞列表"。独立明细表，和帖子统计解耦。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 记录 ID |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 点赞人 |
| `post_id` | INTEGER | NOT NULL, FK→post.post_id | 被赞帖子 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 点赞时间 |

索引：`UNIQUE INDEX idx_like_uid_pid ON user_like(user_id, post_id)`
索引：`INDEX idx_like_pid ON user_like(post_id)`

> **写入联动**：INSERT → post.like_count +1, user_profile.like_num +1（被赞帖子的作者）。DELETE（取消点赞）→ 对应 -1。

### 2.8 user_collect — 用户收藏记录表

记录「我收藏过哪些帖子」。防重复收藏、支持"我的收藏夹"。独立明细表，和帖子统计完全解耦。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 记录 ID |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 收藏人 |
| `post_id` | INTEGER | NOT NULL, FK→post.post_id | 被藏帖子 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 收藏时间 |

索引：`UNIQUE INDEX idx_collect_uid_pid ON user_collect(user_id, post_id)`
索引：`INDEX idx_collect_pid ON user_collect(post_id)`

> **写入联动**：INSERT → post.collect_count +1, user_profile.collect_num +1。DELETE（取消收藏）→ 对应 -1。

### 2.9 user_view — 用户浏览记录表

记录「我最近浏览过哪些帖子」。单用户只保留最近 100 条，既实现浏览历史，又不会让表膨胀。与 `post.view_count` 解耦，只管历史不管计数。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 记录 ID |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 浏览人 |
| `post_id` | INTEGER | NOT NULL, FK→post.post_id | 被浏览帖子 |
| `viewed_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 最近浏览时间 |

索引：`UNIQUE INDEX idx_view_uid_pid ON user_view(user_id, post_id)`

> **写入方式**：同一用户浏览同一帖子时，UPDATE `viewed_at` 而非 INSERT 新行。
>
> **裁剪策略**：单用户最多保留 100 条记录。写入后检查该用户记录数，超过 100 条时按 `viewed_at ASC` 删除最旧的行。由于 `UNIQUE(user_id, post_id)` 约束，重复浏览同一帖子只更新时间戳，不会膨胀行数。

### 2.10 user_share — 用户转发记录表

记录「我转发过哪些帖子」。防重复转发、支持"我的转发"列表。与点赞/收藏逻辑统一，独立解耦。

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 记录 ID |
| `user_id` | INTEGER | NOT NULL, FK→user.user_id | 转发人 |
| `post_id` | INTEGER | NOT NULL, FK→post.post_id | 被转帖子 |
| `created_at` | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | 转发时间 |

索引：`UNIQUE INDEX idx_share_uid_pid ON user_share(user_id, post_id)`

> **写入联动**：INSERT → post.share_count +1。本表不支持取消转发，故 share_count 只增不减。

---

## 3. ER 关系概要

```
user (1) ──── (1) user_profile    — 账户 ←→ 资料，一对一
user (1) ──── (N) post            — 用户发帖，一对多
user (1) ──── (N) user_follow     — 我关注了谁
user (1) ──── (N) user_follow     — 谁关注了我（被关注者维度）
user (1) ──── (N) user_like       — 我点赞的帖子
user (1) ──── (N) user_collect    — 我收藏的帖子
user (1) ──── (N) user_view       — 我浏览的帖子
user (1) ──── (N) user_share      — 我转发的帖子
user (1) ──── (N) post_comment    — 我发表的评论
user (1) ──── (N) comment_like    — 我点赞的评论
post (1) ──── (N) post_comment    — 帖子下的评论
post_comment (1) ──── (N) post_comment — 评论下的回复（parent_comment_id）
post_comment (1) ──── (N) comment_like  — 评论被点赞记录
```

---

## 4. 与现有系统的映射

| 新表 | 现有对应 | 变更说明 |
|------|----------|---------|
| `users` | `users` 表 | 列名 id→user_id，display_name/avatar/bio 移到 user_profile |
| `user_profile` | （无，原在 users 内） | 新增，一对一拆分 |
| `user_follow` | （无） | 全新 |
| `posts` | `posts` 表（TEXT PK） | 新增 user_id/view_count/collect_count/share_count/status/updated_at |
| `post_comments` | `post_comments` 表（TEXT PK） | 新增 user_id/status 列，parent_comment_id 支持回复 |
| `comment_likes` | `post_comment_likes` 表 | 重命名+数据迁移，新增 INTEGER 代理 PK |
| `post_likes` | `post_likes` 表 | 保持既有 schema（TEXT PK），无变更 |
| `user_collect` | （无） | 全新 |
| `user_view` | （无） | 全新，取代现有的前端埋点 |
| `user_share` | （无） | 全新 |

---

## 5. 已定事项

- **存储引擎**：确认使用 **SQLite**。理由：零运维、部署简单、与现有架构一致、面向校园场景的并发量（WAL 模式"一写多读"）足够。统计算法裁剪、冗余字段维护均由应用层实现。

## 6. 已定事项（补充）

- **帖子删除策略**：仅标记帖子本身（`status = 'deleted'`），不级联隐藏关联的评论/点赞/收藏记录。前端查询帖子列表时过滤 `status = 'published'`，但已收藏/已点赞列表中的已删帖子仍可展示标题（标记"已删除"）。
