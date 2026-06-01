# 博学小鲤 · 前端

校园生活智能问答系统「博学小鲤」的 Web 前端，基于 **React 19 + Vite + TypeScript + Vitest**。

## 板块

主界面顶部三板块由 `src/boards.tsx` **注册表统一驱动**——新增板块只需在数组追加一项，顶栏导航和路由都会自动适配：

| 板块 | 路由 | 状态 |
| --- | --- | --- |
| 聊天 | `/chat` | 已对接后端 `POST /chat/messages`；含**模式徽章**（智能回答 / 检索结果）与**可展开的「参考来源」**（基于后端 `sources` 字段） |
| 帖子 | `/posts` | 左侧已对接后端 `GET /reco/recommendations?user_id=<userId>&limit=10&scene=feed&sort=recommended` 帖子信息流，推荐/热门/最新 tab 可切换，推荐 tab 可用“显示已读/互动过的帖子”调试开关查看已消费过滤前后的结果，热门按点赞、阅读全文和评论的加权热度倒序，最新按帖子发布时间倒序；卡片展示标题、作者、发布时间、保留换行的正文、爱心点赞、评论和转发；标题只展示文本，不进入详情页；点击评论在当前卡片内展开评论区，支持默认/最新排序、发表评论、回复、评论点赞和收起；右侧推荐关注暂为静态占位，不请求接口 |
| 社交 | — | 后端已实现关注/收藏/浏览/转发 API（`POST/DELETE /social/follow/{id}`、`POST/DELETE /collect/{post_id}`、`POST /view/{post_id}`、`POST /share/{post_id}` 及对应列表接口），均通过 JWT Bearer Token 认证。消息通知（铃铛/通知页/通知设置）已对接后端真实 API，其余前端页面对接待后续补齐，基本资料和安全设置需要从profile迁移到settings/account |
| 设置 | `/settings` | 本地设置：后端地址（可测连接）、聊天流式输出开关、**主题色 × 5**、深色模式、消息通知入口、用户标识 |
| 消息 | `/notification` | 消息中心：顶部铃铛 + 未读徽章（仅登录态），下拉面板 + 独立列表页，类型筛选（赞/收藏/评论），点击已读跳转原帖 |
| 通知设置 | `/settings/notification` | 通知偏好：点赞/收藏/评论三类开关，左侧导航+内容（同一卡片竖线分隔）+右侧常见问题卡片 |

## 多主题

**明暗 × 5 种强调色**（锦鲤橙 / 沧海青 / 翠竹绿 / 紫荆紫 / 木棉粉），共 10 种组合，**设置页 → 外观**即时切换并记忆：

- 明暗入口：顶栏右上角圆按钮，或设置页「深色模式」开关。
- 配色采用 Tailwind/Radix 色阶（WCAG AA），通过 `--brand-*` + `color-mix` 派生辉光 / 光晕 / 柔色，**加新主题仅需 5 行**：在 `src/features/settings/types.ts` 追加一项 + `src/index.css` 加一个 `[data-accent='xxx']` 块。

## 目录结构

```
src/
  api/           后端接口封装（client / chatApi / postsApi / types，严格对应 docs/api-contract.md）
  boards.tsx     板块注册表（导航 + 路由单一数据源）
  components/    通用组件（SVG 图标集 icons.tsx、NotificationBell 消息铃铛）
  features/
    auth/        authStore / useAuth / AuthGuard（JWT 认证状态管理，useSyncExternalStore）
    chat/        useChat / MessageList（含模式徽章 + 来源） / ChatInput
    notifications/ 类型定义、notificationStore（已对接真实 API）、useNotifications
    posts/       PostActions / PostComments / PostModal（帖子互动、卡片内评论区与占位弹窗）
    settings/    settingsStore（响应式单一数据源，useSyncExternalStore） / useSettings
  layout/        MainLayout（玻璃态顶栏、品牌、消息铃铛、用户菜单、主题切换按钮）
  pages/         ChatPage / PostsPage / LoginPage / SettingsPage / NotificationPage / NotificationSettingsPage
  test/          Vitest 全局测试配置
  index.css      设计系统（主题 token + 多主题覆盖块 + 组件样式）
```

## 命令

```bash
npm install        # 安装依赖
npm run dev        # 本地开发（http://localhost:5173）
npm run test       # 运行测试（Vitest，先写测试后写实现）
npm run lint       # ESLint 检查
npm run build      # 类型检查 + 生产构建
```

## 后端联调

- 默认后端地址 `http://127.0.0.1:8011`，可在「设置」板块改地址并测连接。
- `http://localhost:5173` 和 `http://127.0.0.1:5173` 是 Vite 前端开发服务地址，不是后端地址；设置页会拒绝保存这类地址，避免发布帖子时请求落到前端服务并返回 `Not Found`。
- 浏览器直连后端需后端开启 CORS（后端 `.env` 配 `CORS_ALLOW_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`，已是默认值）。
- 接口字段严格对应 [../docs/api-contract.md](../docs/api-contract.md)；后端字段改名只波及 `src/api/`（`useChat` 把后端 snake_case 映射为前端 camelCase 模型）。
- 后端帖子推荐接口为 `GET /reco/recommendations?user_id=<userId>&limit=10&scene=feed&sort=recommended|hot|latest`；后端根据传入的 `user_id` 返回 `liked_by_me` 和 `author_user_id`，`sort=hot` 按 `like_count * 3 + read_count * 2 + comment_count * 4` 排序，`sort=latest` 按帖子发布时间倒序，请求失败时不使用本地 demo 数据兜底。推荐 tab 的“显示已读/互动过的帖子”开关会追加 `disable_consumed_filter=true`，用于本地调试已消费帖子过滤；热门和最新 tab 不受该开关影响。
- 发布帖子调用 `POST /posts`，通过 JWT `Authorization: Bearer <token>` 认证；请求体包含 `title`、`content`、`board`；标题限制 40 字，正文限制 1500 字。发布入口在帖子页内打开非全屏子界面，发布成功后把新帖插入当前信息流顶部，正文在卡片中保留用户输入的换行。
- 删除帖子调用 `DELETE /posts/{post_id}`，通过 JWT 认证。只有 `author_user_id` 与当前用户 ID 一致的帖子会在前端显示删除入口，后端仍会做权限校验。
- 后端不提供浏览数字段；评论数以后端评论表实时派生的 `comment_count` 为准，口径为主评论 + 一层回复。
- 点赞/取消点赞调用 `POST /posts/{post_id}/like` / `DELETE /posts/{post_id}/like`，通过 JWT `Authorization: Bearer <token>` 认证。
- 评论列表调用 `GET /posts/{post_id}/comments?user_id=<userId>&sort=default|latest`；默认排序按点赞优先，最新排序按发布时间优先。`user_id` 为可选参数，传入后返回 `liked_by_me`。
- 发表评论 / 回复调用 `POST /posts/{post_id}/comments`，通过 JWT 认证。回复只支持挂在主评论下的一层结构；评论点赞调用 `POST /posts/{post_id}/comments/{comment_id}/like`，取消点赞调用对应 `DELETE`，均通过 JWT 认证。
- SSE 流式回答接口已预留，若部署到 Nginx 反代请保持 `proxy_buffering off`（后端响应已带 `X-Accel-Buffering: no`）。

## 测试

采用「先写测试后写实现」（TDD）方式开发，覆盖 API 封装、设置存储与主题、聊天逻辑、路由、各板块页面。运行 `npm run test` 查看。
