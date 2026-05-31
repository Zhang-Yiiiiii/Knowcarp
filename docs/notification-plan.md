# 消息通知功能开发计划

为 KnowCarp（博学小鲤）新增类似知乎的消息提醒功能：顶部导航栏右侧增加消息铃铛图标，显示未读数量徽章，点击弹出消息下拉面板，同时构建独立的消息中心页面和通知偏好设置。

当前阶段实现前端 UI（mock 数据），后端 API 和数据库后续补全。

## 路由设计

| 路径 | 页面 | 说明 |
|------|------|------|
| `/notification` | `NotificationPage` | 消息中心（MainLayout 内） |
| `/settings/notification` | `NotificationSettingsPage` | 通知偏好设置（MainLayout 内） |

铃铛本身不注册到 `boards.tsx`（不属于主导航），通过 `/notification` 独立路由访问，参考 `/profile` 页面的模式。

## 组件树

```
MainLayout
  .app-header-actions
    -> Admin button (已有)
    -> UserMenu / Login (已有)
    -> NotificationBell          <- 新增
        state: { isOpen: boolean }
        renders:
          button.notif-bell-btn (40x40, 与 theme-toggle 一致)
            BellIcon
            span.notif-bell-badge (条件渲染, unreadCount > 0)
          div.notif-bell-dropdown (条件渲染, isOpen)
            div.notif-bell-dropdown-list (可滚动)
              notif-bell-item x N
            div.notif-bell-dropdown-footer
              a -> /settings/notification (设置)
              a -> /notification (查看全部)

NotificationPage
  state: { activeTab: NotificationType | 'all' }
    section.notif-page
      header.notif-page-header
      div.notif-grid (双列布局)
        section.notif-list-panel (左侧)
          div.notif-tabs (全部/赞/收藏/评论)
          div.notif-list (消息卡片列表)
        aside.notif-side-stack (右侧)
          推荐关注 placeholder (复用 PostsPage 同款)

NotificationSettingsPage
    section.page
      div.settings-layout (三列 flex, gap: 18px)
        div.settings-card.settings-main (左侧白色卡片: 导航+内容)
          nav.settings-sidebar (156px, border-right 竖线分隔)
            div.settings-sidebar-title ("设置")
            button.settings-nav-item ("账号与密码")
            button.settings-nav-item--active ("消息")
          div.settings-content (flex 自适应, padding: 24px 28px)
            settings-content-header
            settings-row: 点赞/收藏/评论通知开关
        aside.settings-card.settings-faq (右侧独立白色卡片, 210px)
          常见问题列表
```

## 数据类型

```typescript
type NotificationType = 'like' | 'collect' | 'comment' | 'system'

interface Notification {
  id: string
  type: NotificationType
  title: string
  content: string
  isRead: boolean
  created_at: string          // ISO 8601
  source_post_id?: string     // 可跳转到帖子，跳转路径: /posts?highlightId=<source_post_id>
  source_user_name?: string   // 触发用户
}
```

`AppSettings` 扩展字段（默认均为 `true`）：

- `notifyLikeEnabled: boolean`
- `notifyCollectEnabled: boolean`
- `notifyCommentEnabled: boolean`

**注意**：`system` 类型没有偏好开关，始终显示且不可关闭。消息中心 tab 只列出 `全部 / 赞 / 收藏 / 评论`，系统通知出现在全部和各自所属类型中。

### 旧 localStorage 设置迁移

`settingsStore.ts` 的 `loadSettings()` 使用字段级白名单读取。新增字段必须在其中对缺失旧数据做兼容回填，否则旧用户（无新字段）加载设置会缺少 key：

```typescript
// 在 createDefaultSettings() 中添加默认值
function createDefaultSettings(): AppSettings {
  return {
    // ... 现有字段 ...
    notifyLikeEnabled: true,
    notifyCollectEnabled: true,
    notifyCommentEnabled: true,
  }
}

// 在 loadSettings() 中做兼容读取
const parsed = JSON.parse(raw)
return {
  // ... 现有字段 ...
  notifyLikeEnabled: parsed.notifyLikeEnabled !== false,       // 缺失旧数据 → true
  notifyCollectEnabled: parsed.notifyCollectEnabled !== false,
  notifyCommentEnabled: parsed.notifyCommentEnabled !== false,
}
```

`!== false` 策略：只有明确存了 `false` 才关闭；旧数据缺失 key、`null`、`undefined`、或显式 `true` 均视为开启。

## 已读交互行为

点击单条通知时：

1. 将该通知标记为 `isRead = true`（`markNotificationRead(id)`）
2. 如果 `source_post_id` 存在，跳转到 `/posts?highlightId=<source_post_id>`
3. 下拉面板和消息中心的已读状态**共享同一 store**，一侧标已读后另一侧同步更新

下拉面板顶部有"全部已读"按钮（`markAllRead()`），一键标记所有通知为已读。徽章数字随之清零。

## 登录态

`NotificationBell` 仅在用户**已登录**时渲染（与 `UserMenu` 同条件）。游客不展示铃铛和 mock 私人消息，避免产品语义混淆。

`MainLayout.tsx` 中的插入位置：

```tsx
{isAuthenticated ? (
  <>
    <NotificationBell />
    <UserMenu />
  </>
) : (
  <button className="login-btn" onClick={() => navigate('/login')}>登录</button>
)}
```

## 状态管理

通知数据通过 `useSyncExternalStore` + 内存状态管理，遵循 `settingsStore.ts` 的既有模式：

- `notificationStore.ts`：内存状态 + 监听器集合，暴露 `getNotificationsSnapshot`、`subscribeNotifications`、`markNotificationRead`、`markAllRead`
- `useNotifications.ts`：封装 store，计算 `unreadCount`，按 `AppSettings` 中的通知偏好过滤类型（`system` 类型始终不过滤）

当前阶段数据来源为 mock（`mockNotifications.ts`，25+ 条中文通知），后续切换为 API 调用时只需替换 store 初始化源。

## CSS 设计（`notif-*` 命名空间）

沿用项目全局单 CSS 文件的惯例，在 `index.css` 末尾追加 `notif-*` 前缀类名：

| 类名 | 用途 |
|------|------|
| `.notif-bell` | 铃铛+下拉面板的相对定位容器 |
| `.notif-bell-btn` | 铃铛按钮（40x40，grid 居中，与 theme-toggle 一致） |
| `.notif-bell-badge` | 红色数字徽章（绝对定位，右上角） |
| `.notif-bell-dropdown` | 下拉面板（360px 宽，绝对定位） |
| `.notif-bell-dropdown-list` | 消息列表区（可滚动） |
| `.notif-bell-dropdown-footer` | 底部操作栏（设置 + 查看全部） |
| `.notif-bell-item` / `.notif-bell-item--unread` | 单条消息行，未读带左侧品牌色指示条 |
| `.notif-grid` | 消息中心双列网格（复用 posts 模式） |
| `.notif-list-panel` | 左侧消息列表面板 |
| `.notif-side-stack` | 右侧 sticky 侧边栏 |
| `.notif-tabs` / `.notif-tab` / `.notif-tab--active` | 类型筛选标签 |
| `.notif-card` / `.notif-card--unread` | 消息卡片 |
| `.notif-type-icon` | 类型图标（赞/收藏/评论/系统） |
| `.settings-layout` | 设置页三列 flex 布局（gap: 18px） |
| `.settings-main` | 左侧主卡片（导航+内容合并，overflow: hidden） |
| `.settings-sidebar` | 左侧导航栏（156px，border-right 竖线分隔） |
| `.settings-nav-item` / `--active` | 导航项，选中态品牌色背景+左侧竖线 |
| `.settings-content` | 中间内容区（flex: 1，padding: 24px 28px） |
| `.settings-faq` | 右侧常见问题独立卡片（210px） |

响应式：960px 断点折叠为单列，下拉面板在窄屏限制 `max-width: calc(100vw - 32px)`；≤780px 隐藏 FAQ；≤640px 设置页折叠为上下布局。

## 文件变更清单

### 新建源文件（7 个）

| 文件 | 说明 |
|------|------|
| `frontend/src/features/notifications/types.ts` | 通知类型定义 |
| `frontend/src/features/notifications/mockNotifications.ts` | Mock 数据生成 |
| `frontend/src/features/notifications/notificationStore.ts` | 状态管理 |
| `frontend/src/features/notifications/useNotifications.ts` | React Hook |
| `frontend/src/components/NotificationBell.tsx` | 铃铛 + 下拉面板组件 |
| `frontend/src/pages/NotificationPage.tsx` | 消息中心页面 |
| `frontend/src/pages/NotificationSettingsPage.tsx` | 通知设置页面 |

### 新建测试文件（4 个）

| 文件 | 说明 |
|------|------|
| `frontend/src/features/notifications/notificationStore.test.ts` | Store 单测：加载、已读标记、全部已读、未读计数 |
| `frontend/src/components/NotificationBell.test.tsx` | 铃铛渲染、徽章数字、下拉打开/关闭、跳转链接 |
| `frontend/src/pages/NotificationPage.test.tsx` | 路由渲染、类型筛选标签、消息列表展示 |
| `frontend/src/pages/NotificationSettingsPage.test.tsx` | 设置页渲染、开关切换、偏好持久化 |

### 修改文件（7 个）

| 文件 | 变更 |
|------|------|
| `frontend/src/components/icons.tsx` | 新增 `BellIcon` SVG 组件 |
| `frontend/src/layout/MainLayout.tsx` | `.app-header-actions` 插入 `<NotificationBell />`（仅登录态） |
| `frontend/src/App.tsx` | 新增 `/notification`、`/settings/notification` 路由 |
| `frontend/src/features/settings/types.ts` | `AppSettings` 新增通知偏好字段 |
| `frontend/src/features/settings/settingsStore.ts` | 默认值扩展 + `loadSettings()` 旧数据兼容回填 |
| `frontend/src/pages/SettingsPage.tsx` | 新增"通知设置"入口 |
| `frontend/src/index.css` | 追加 `notif-*` + `settings-*` CSS 规则 |

## 实现步骤

1. 在 `icons.tsx` 新增 `BellIcon` SVG 组件
2. 创建 `features/notifications/types.ts` 类型定义，同步扩展 `AppSettings`
3. 创建 `features/notifications/mockNotifications.ts` mock 数据
4. 创建 `features/notifications/notificationStore.ts` + `useNotifications.ts`（含 `markNotificationRead`、`markAllRead`）
5. 更新 `features/settings/settingsStore.ts`：默认值 + `loadSettings()` 旧数据兼容回填（`parsed.field !== false` 策略）
6. 构建 `NotificationBell.tsx` 组件（click-outside-to-close 参考 `UserMenu.tsx`），包含：
   - 已登录才渲染
   - 点击单条通知 → `markNotificationRead(id)` + 有 `source_post_id` 则跳转 `/posts?highlightId=<id>`
   - 下拉面板"全部已读"按钮
   - 徽章数字随已读状态实时更新
7. 构建 `NotificationPage.tsx`（双列布局参考 `PostsPage.tsx`），包含：
   - 类型筛选标签：全部 / 赞 / 收藏 / 评论（`system` 出现在全部中）
   - 点击消息卡片 → `markNotificationRead(id)` + 跳转
   - 已读状态与下拉面板共享同一 store
8. 构建 `NotificationSettingsPage.tsx`（三列卡片布局，左侧导航+内容在同一白色卡片，右侧 FAQ 独立卡片）
   - 左侧导航含"账号与密码"（占位）和"消息"
   - 三条通知开关：点赞/收藏/评论，系统通知说明不可关闭
9. 修改 `MainLayout.tsx`：仅登录态渲染 `<NotificationBell />`
10. 修改 `App.tsx`：新增 `/notification`、`/settings/notification` 路由
11. 修改 `SettingsPage.tsx`：新增"通知设置"入口
12. 在 `index.css` 追加所有 `notif-*` + `settings-*` 规则
13. 编写测试文件并运行 `npm run test`

## 验证流程

1. `cd frontend && npm run lint` — 类型与代码检查
2. `cd frontend && npm run test` — 运行全部测试，确保：
   - 通知 store：加载、已读标记、全部已读、未读计数正确
   - 通知偏好：旧数据缺失字段回填 `true`，切换开关后持久化正确
   - 铃铛组件：未登录不渲染，已登录显示徽章，下拉打开/关闭，已读点击跳转
   - 消息中心：路由渲染，类型筛选，已读状态同步
   - 设置页面：开关渲染与切换，旧 localStorage 兼容
3. `cd frontend && npm run build` — 生产构建
4. `cd frontend && npm run dev`，浏览器验证：
   - 顶栏铃铛图标 + 红色徽章数字（仅登录态）
   - 点击铃铛弹出下拉面板，消息列表可滚动
   - 点击单条通知 → 标已读 + 徽章减 1 + 有原帖则跳转 `/posts?highlightId=...`
   - 点击"全部已读" → 徽章清零
   - 点击"设置"跳转 `/settings/notification`
   - 点击"查看全部消息"跳转 `/notification`
   - 消息中心页面：类型筛选标签 + 消息卡片列表 + 右侧推荐关注侧边栏
   - 消息中心点击卡片 → 标已读状态与下拉面板同步
   - 通知设置页面：左侧导航 + 三个 toggle 开关 + 右侧常见问题
   - 开关关闭后下拉面板和消息中心均不展示对应类型通知
   - 切换 dark/light 主题验证样式适配
   - 清除 localStorage 模拟旧用户，验证默认全开
