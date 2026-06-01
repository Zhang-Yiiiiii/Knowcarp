# 消息通知功能开发计划

为 KnowCarp（博学小鲤）实现完整的消息通知系统：后端数据库 + API + 前端 UI + 真实数据连通。

---

## 关键架构决策

### 帖子互动接口需要先迁移到 JWT

**现状问题**：`POST /posts/{post_id}/like`、`POST /posts/{post_id}/comments` 等帖子互动接口使用 `?user_id=...` 查询参数传递用户身份（未鉴权字符串），但通知系统需要真实的 INTEGER `users.user_id` 来：
- 创建通知时写入 `sender_user_id`（谁触发了互动）
- 查询帖子作者作为 `recipient_user_id`（通知发给谁）
- 评论回复通知需要知道被回复评论的作者

**决策**：作为通知系统的前置任务，将以下帖子互动端点从 `?user_id=...` 迁移到 JWT `get_current_user`：

| 端点 | 当前模式 | 迁移后 |
|------|---------|--------|
| `POST /posts/{post_id}/like` | `user_id: str = Query(...)` | `current_user = Depends(get_current_user)` |
| `DELETE /posts/{post_id}/like` | 同上 | 同上 |
| `POST /posts/{post_id}/comments` | 同上 | 同上 |
| `POST /posts/{post_id}/comments/{comment_id}/like` | 同上 | 同上 |
| `DELETE /posts/{post_id}/comments/{comment_id}/like` | 同上 | 同上 |

以下端点保持不变（游客可读，可选鉴权）：
- `GET /posts/{post_id}` — `user_id` 改为 optional，用于 liked_by_me 判断
- `GET /posts/{post_id}/comments` — 同上

`POST /posts`（发帖）和 `DELETE /posts/{post_id}`（删帖）也迁移到 JWT。

### comment_id 类型

现有 `post_comments.comment_id` 是 TEXT（格式 `comment-<uuid>`），不是 INTEGER。通知表的 `comment_id` 列使用 TEXT 与之匹配。

### 通知表不强依赖 users 外键

`notifications` 表的 `recipient_user_id` 和 `sender_user_id` 使用 INTEGER 但不加 FOREIGN KEY 约束。原因：
- 用户可能被删除（软删除），通知应保留
- 旧游客数据迁移期间 sender 可能为 0（系统触发）
- 通知是只增不改的日志表，不需要级联删除

### 互动钩子位置

通知创建钩子放在 **API 端点层**（endpoints/*.py），不在 store 层。store 只负责原子 CRUD，端点层负责编排（先完成互动 → 再创建通知）。这样：
- 避免 store 间循环依赖
- unlike/uncollect 不触发通知（只增不删）
- 通知创建失败不影响主互动（日志警告，不抛异常）

---

## 1. 数据库设计

### 1.1 新表：notifications

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 通知唯一标识 |
| `recipient_user_id` | INTEGER | NOT NULL | 接收通知的用户 |
| `sender_user_id` | INTEGER | NOT NULL | 触发通知的用户（0 = 系统） |
| `type` | TEXT | NOT NULL, CHECK(type IN ('like','collect','comment','system')) | 通知类型 |
| `post_id` | TEXT | — | 关联帖子 ID（like/collect/comment 必填） |
| `comment_id` | TEXT | — | 关联评论 ID（comment 类型选填） |
| `title` | TEXT | NOT NULL | 通知标题 |
| `content` | TEXT | NOT NULL | 通知正文摘要 |
| `is_read` | INTEGER | NOT NULL, DEFAULT 0 | 0=未读, 1=已读 |
| `created_at` | TEXT | NOT NULL, DEFAULT (datetime('now','localtime')) | 创建时间 |

索引：
- `INDEX idx_notif_recipient ON notifications(recipient_user_id, created_at DESC)`
- `INDEX idx_notif_recipient_unread ON notifications(recipient_user_id, is_read)`

### 1.2 通知生成规则

| 互动 | 触发端点 | recipient | sender | title 格式 |
|------|---------|-----------|--------|-----------|
| 点赞帖子 | `POST /posts/{id}/like` | 帖子作者 | 当前用户 | `{sender_nickname} 赞了你的帖子` |
| 收藏帖子 | `POST /collect/{id}` | 帖子作者 | 当前用户 | `{sender_nickname} 收藏了你的帖子` |
| 评论帖子 | `POST /posts/{id}/comments` (无 parent) | 帖子作者 | 当前用户 | `{sender_nickname} 评论了你的帖子` |
| 回复评论 | `POST /posts/{id}/comments` (有 parent) | 被回复评论作者 | 当前用户 | `{sender_nickname} 回复了你的评论` |

**约束**：
- `sender_user_id == recipient_user_id` 时跳过（自己互动不通知）
- 同一 sender 对同一 post 的同类型通知，24h 内 UPDATE created_at 而非 INSERT（去重）。评论通知例外：每条评论/回复独立通知
- unlike / uncollect 不删除已生成的通知（通知是日志，只增不删）
- system 类型由管理后台或系统自动生成

---

## 2. 前置任务：帖子互动接口 JWT 迁移

### 2.1 后端变更

**`backend/app/persistence/post_store.py`**：
- `post_likes` 表：`user_id` 从 TEXT 改为 INTEGER（需迁移脚本）
- `comment_likes` 表：`user_id` 从 TEXT 改为 INTEGER（需迁移脚本）
- `create_comment`：INSERT 语句补上 `user_id` 列
- `PostCommentRecord`：新增 `author_user_id: int | None` 字段
- `_row_to_comment`：填充 `author_user_id` 从 `post_comments.user_id`
- `like_post` / `unlike_post`：参数 `user_id: str` → `user_id: int`
- `like_comment` / `unlike_comment`：同上
- `list_posts` / `get_post`：`user_id` 用于 liked_by_me 判断，保留 `str | None`（推荐/浏览链路继续传 visitor 字符串，不影响通知）
- 新增公开方法 `get_post_author_user_id(post_id) -> int | None` 查询帖子作者（端点层调用）
- 新增公开方法 `get_comment_author_user_id(comment_id) -> int | None` 查询评论作者（回复通知用）

**`backend/app/persistence/collect_store.py`**：
- `collect()` 方法返回 `bool`（True=新插入，False=已存在/重复收藏）。端点层只在 True 时创建通知，避免重复收藏刷通知

**`backend/app/api/endpoints/posts.py`** — 仅以下端点迁移到 JWT（写操作）：
- `like_post`、`unlike_post`：`user_id: str = Query(...)` → `current_user: UserRow = Depends(get_current_user)`
- `create_post_comment`、`like_post_comment`、`unlike_post_comment`：同上
- `create_post`、`delete_post`：同上

以下端点**保留**现有 `?user_id=` 字符串模式（读操作 / 行为埋点，不产生通知）：
- `get_post_detail`：`user_id: str | None` 保留，仅用于 liked_by_me 判断（游客/登录均可用）
- `list_post_comments`：`user_id: str | None` 保留，同上
- `record_post_events`：`user_id: str` 保留，行为埋点继续接受 visitor ID
- `/reco/recommendations`：`user_id: str | None` 保留，推荐流继续支持游客模式

**PostStore 双语义处理**：写操作（like/comment）的 `user_id` 是 INTEGER（来自 JWT），读操作（list_posts/get_post/推荐）的 `user_id` 仍为 `str | None`（游客字符串或登录用户 ID 字符串）。Store 内部对读路径已有 `_author_name_for_user` 兼容逻辑（尝试 int 解析 → 查 users 表 → 回退原始字符串），保持不变。

**数据迁移**（`scripts/migrate_post_likes_user_id.py` 或内联 SQL）：
- `post_likes` 表中纯数字 `user_id` 转换 INTEGER，非数字行（游客历史数据）清理
- `comment_likes` 同上

### 2.2 前端变更

**`frontend/src/api/postsApi.ts`**：
- `setPostLiked`：移除 `userId` 参数和 `?user_id=` 查询串，改用 `Authorization: Bearer <token>` header
- `createPostComment`：同上
- `setPostCommentLiked`：同上
- `createPost`、`deletePost`：同上
- `fetchPostComments`：`userId` 改为可选 token header（传 token 则服务端用 `get_optional_user` 返回 liked_by_me）
- `trackPostEvents`：保留 `userId` 参数（行为埋点继续支持 visitor ID，不迁移到 JWT）
- 新增 `getToken` import 从 `authStore`

**调用方更新**（`PostsPage.tsx`、`PostActions.tsx`、`PostComments.tsx` 等）：
- 写操作（点赞/评论/发帖/删帖）：移除 `userId` 参数传递，API 层自动附 token
- 读操作（fetchPostComments、推荐、埋点）：保留现有 `userId` 传参逻辑不变
- 保留 `effectiveUserId` 仅用于本地 UI 逻辑（如判断"我发布的"）

**未登录 UX 处理**（`PostsPage.tsx` + `PostActions.tsx`）：
- **发布按钮**：未登录时文案改为"登录后发布"，点击跳转 `/login`（而非打开发布面板）
- **点赞按钮**：未登录时点击 → `navigate('/login')`（不调 API），视觉上不禁用但拦截跳登录
- **评论展开**：未登录时仍然可展开查看已有评论（读操作），但评论输入框显示"登录后参与讨论"并禁用提交
- **收藏按钮**：同上（如当前已实现则保持一致，否则补上）
- **新增前端测试**：验证未登录时点赞/发布/评论跳登录行为

### 2.3 契约更新

**`docs/api-contract.md`**：
- 更新帖子互动接口：认证方式从 `?user_id=...` 改为 `Authorization: Bearer <token>`
- 标记游客模式不再支持写操作

---

## 3. 后端通知系统实现

### 3.1 新建文件

| 文件 | 说明 |
|------|------|
| `backend/app/persistence/notification_store.py` | 通知持久层 |
| `backend/app/api/endpoints/notifications.py` | 通知 API 端点 |
| `tests/test_notification_store.py` | notification_store 测试 |
| `tests/test_notification_api.py` | 通知 API 测试 |

### 3.2 修改文件

| 文件 | 变更 |
|------|------|
| `backend/app/api/routes.py` | 注册 notifications router |
| `backend/app/models/schemas.py` | 新增通知 Pydantic 模型 |
| `backend/app/api/endpoints/posts.py` | like/comment 成功后调用 notification_store 创建通知 |
| `backend/app/api/endpoints/collect.py` | collect 成功后调用 notification_store 创建通知 |
| `docs/api-contract.md` | 新增通知接口契约 |

### 3.3 notification_store.py

```python
@dataclass(frozen=True)
class NotificationRow:
    id: int
    recipient_user_id: int
    sender_user_id: int
    type: str  # 'like' | 'collect' | 'comment' | 'system'
    post_id: str | None
    comment_id: str | None
    title: str
    content: str
    is_read: bool
    created_at: str

class NotificationStore:
    def _ensure_schema(self)
    def create(self, *, recipient_user_id, sender_user_id, type, post_id=None,
               title, content, comment_id=None) -> int  # 返回通知 ID
    def get_notifications(self, user_id, *, type_filter=None, page=1, page_size=20)
        -> list[NotificationRow]
    def get_unread_count(self, user_id) -> int
    def mark_read(self, notification_id, user_id) -> bool    # False = 不存在或无权
    def mark_all_read(self, user_id) -> int                  # 返回标记数量

notification_store = NotificationStore()
```

### 3.4 API 端点

```
GET    /notifications               # 通知列表（?type=like&page=1&page_size=20）
GET    /notifications/unread-count  # 未读数量
POST   /notifications/{id}/read     # 标记单条已读
POST   /notifications/read-all      # 全部已读
```

全部需要 `Depends(get_current_user)`，操作范围仅限 `recipient_user_id == current_user.id`。

### 3.5 互动钩子集成

在端点层创建通知（伪代码）：

```python
# posts.py — like_post 成功后
if state and state.liked_by_me:
    try:
        author_uid = store._get_post_author_user_id(post_id)
        if author_uid and author_uid != current_user.id:
            post = store.get_post(post_id, user_id=current_user.id)
            sender_name = current_user.display_name or current_user.username
            notification_store.create(
                recipient_user_id=author_uid,
                sender_user_id=current_user.id,
                type='like',
                post_id=post_id,
                title=f'{sender_name} 赞了你的帖子',
                content=f'"{post.title}"',
            )
    except Exception:
        pass  # 通知创建失败不影响主互动
```

collect 端点同理。评论端点需额外查询被回复评论的作者（reply 场景）。

---

## 4. 前端实现

### 4.1 新建文件

| 文件 | 说明 |
|------|------|
| `frontend/src/api/notificationsApi.ts` | 通知 API 封装 |

### 4.2 修改文件

| 文件 | 变更 |
|------|------|
| `frontend/src/api/types.ts` | 新增 Notification 相关 TS 类型 |
| `frontend/src/features/notifications/types.ts` | 与后端 schema 对齐 |
| `frontend/src/features/notifications/notificationStore.ts` | 从 mock 数据切换到 API 调用 |
| `frontend/src/features/notifications/useNotifications.ts` | 新增 loading/error/refresh；未登录返回空 |
| `frontend/src/components/NotificationBell.tsx` | 接入真实数据 |
| `frontend/src/pages/NotificationPage.tsx` | 接入真实数据 + loading/empty 状态 |
| `frontend/src/pages/NotificationSettingsPage.tsx` | 修复开关 data-checked bug |
| `frontend/src/pages/SettingsPage.tsx` | 新增"消息通知"入口；清理"一期暂无登录"旧文案 |
| `frontend/src/test/setup.ts` | afterEach 添加 resetNotificationStore() |

### 4.3 删除文件

| 文件 | 原因 |
|------|------|
| `frontend/src/features/notifications/mockNotifications.ts` | 切换真实 API |
| `frontend/notification-preview.html` | 独立预览，已废弃（已删除） |

### 4.4 前端数据流

```
useNotifications()
  ├─ 依赖 useAuth().isAuthenticated
  ├─ 未登录 → 空列表，unreadCount = 0
  ├─ 已登录 → GET /notifications (带 Authorization header)
  ├─ unreadCount → GET /notifications/unread-count
  ├─ markAsRead(id) → POST /notifications/{id}/read
  └─ markAllRead() → POST /notifications/read-all
```

`notificationsApi.ts` 显式接收 `token: string` 参数，`useNotifications` 从 `useAuth` 取 token 传入。未登录时不发起请求。

### 4.5 SettingsPage 更新

- 新增"消息通知"入口行（`settings-field--row` + `ghost-button` 跳转 `/settings/notification`）
- 清理"账户"卡片中"一期暂无登录功能"的旧文案

---

## 5. 测试

### 5.1 后端

| 文件 | 覆盖 |
|------|------|
| `tests/test_notification_store.py` | 建表自愈、创建通知、去重（24h 同 sender+post+type）、已读标记、全部已读、未读计数、分页 |
| `tests/test_notification_api.py` | 未认证 401、GET 列表/过滤/分页、POST 标记已读（无权 404）、全部已读、unread-count |

### 5.2 前端

| 文件 | 覆盖 |
|------|------|
| `frontend/src/features/notifications/notificationStore.test.ts` | store 状态管理 |
| `frontend/src/components/NotificationBell.test.tsx` | 铃铛渲染、徽章、下拉交互 |
| `frontend/src/pages/NotificationPage.test.tsx` | 页面渲染、类型筛选、消息列表 |
| `frontend/src/pages/NotificationSettingsPage.test.tsx` | 设置页渲染、开关切换、偏好持久化 |

---

## 6. 实施步骤

### Phase 0：前置 — 帖子互动 JWT 迁移
1. `post_store.py`：`post_likes.user_id` / `comment_likes.user_id` TEXT→INTEGER；`create_comment` 补 `user_id`；`PostCommentRecord` 加 `author_user_id`；新增公开方法 `get_post_author_user_id` / `get_comment_author_user_id`
2. `collect_store.py`：`collect()` 返回 `bool`（True=新插入，False=重复），端点层做幂等判定
3. `posts.py` 端点：写操作（like/comment/create/delete）迁移到 `get_current_user`；读操作和埋点（get_post/list_comments/post_events）保留 `?user_id=` 字符串模式
4. `postsApi.ts`：写操作方法移除 `userId` 参数，改用 token header；埋点保留 visitor ID
5. `PostsPage.tsx` / `PostActions.tsx`：未登录时点赞/评论/发布跳登录；发布按钮文案改为"登录后发布"
6. 更新 `docs/api-contract.md` 帖子互动接口契约
7. 编写未登录 UX 前端测试（点赞/评论/发布跳登录）
8. 运行 `pytest` + `npm run test` 确认无回归

### Phase 1：后端通知系统
6. `notification_store.py`：建表 + CRUD + 去重逻辑
7. `schemas.py`：通知 Pydantic 模型
8. `notifications.py`：4 个 API 端点
9. `routes.py`：注册 router
10. 编写后端测试 `test_notification_store.py` + `test_notification_api.py`
11. 更新 `docs/api-contract.md` 通知接口契约

### Phase 2：互动钩子集成
12. `posts.py` like 端点：创建通知
13. `posts.py` comment 端点：创建通知（含 reply 场景查被回复者）
14. `collect.py` collect 端点：创建通知
15. 验证：点赞/收藏/评论后检查通知表

### Phase 3：前端接入真实 API
16. `notificationsApi.ts`：API 封装
17. `api/types.ts`：通知类型定义
18. `notificationStore.ts`：切换 API，删除 mock 依赖
19. `useNotifications.ts`：loading/error/未登录跳过
20. 删除 `mockNotifications.ts`

### Phase 4：Bug 修复 + 功能补全
21. `NotificationSettingsPage.tsx`：开关加 `data-checked`
22. `SettingsPage.tsx`：新增消息通知入口 + 清理旧文案
23. 4 个前端测试文件

### Phase 5：验证闭环
24. `pytest` — 后端全量测试
25. `npm run lint` + `npm run test` + `npm run build` — 前端验证
26. 启动前后端，浏览器验证完整通知链路

---

## 7. 验证清单

> 验证日期：2026-06-01，基于代码审查 + 后端 API 测试（25/25）+ 前端测试（17/17）+ Playwright 浏览器端到端验证。

- [x] 点赞帖子 → 通知表出现记录（recipient=作者, sender=点赞者）
- [x] 收藏帖子 → 通知表出现记录
- [x] 评论帖子 → 通知表出现记录
- [x] 回复评论 → 通知表出现记录（recipient=被回复者）
- [x] 自己给自己点赞/评论 → 不生成通知（已修复：endpoint 层增加 `author_uid == sender.id` 检查）
- [x] 24h 内重复点赞 → UPDATE 旧通知而非 INSERT
- [x] `GET /notifications` 分页+过滤正确
- [x] `GET /notifications/unread-count` 返回正确数字
- [x] `POST /notifications/{id}/read` 标记已读
- [x] `POST /notifications/read-all` 全部已读
- [x] 前端：登录后铃铛显示未读徽章
- [x] 前端：点击通知标已读 + 跳转帖子
- [x] 前端：全部已读 → 徽章清零
- [x] 前端：通知设置开关视觉反馈正常（data-checked 修复）
- [x] 前端：SettingsPage → 消息通知入口可跳转
- [x] 前端：未登录不显示铃铛，不请求通知 API
- [x] 前端：未登录时点赞按钮 → 跳转登录页
- [x] 前端：未登录时发布按钮显示"登录后发布" → 点击跳登录
- [x] 前端：未登录时评论展开可读，输入框禁用提示登录
- [x] 前端：dark/light 主题适配

---

## 进度追踪

| 日期 | 进度 |
|------|------|
| 2026-05-31 | 计划制定。前端 UI/CSS/路由已就绪（mock 数据）。确定 Phase 0 前置迁移任务。 |
| 2026-05-31 | **Phase 0 完成**。JWT 迁移。测试：后端 22/26（4 预存），前端 131/133。 |
| 2026-05-31 | **Phase 1 完成**。通知后端：store + schemas + 4 个 API 端点 + 路由。测试 25/25。 |
| 2026-05-31 | **Phase 2 完成**。互动钩子：like/collect/comment 端点创建通知。去重 + 回复通知。 |
| 2026-05-31 | **Phase 3+4 完成**。前端 API 接入：notificationsApi.ts + store 切换 API + 组件更新 + 删除 mock + data-checked 修复 + SettingsPage 入口。TS 零错误，131/133 通过。 |
| 2026-05-31 | **Phase 1 完成**。通知后端完成：notification_store.py（建表+CRUD+去重）、schemas.py（NotificationItem/List/UnreadCount）、notifications.py（4 个 API 端点）、routes.py 注册。测试：store 17/17 + API 8/8 = 25/25 通过。api-contract 新增通知接口文档。 |
