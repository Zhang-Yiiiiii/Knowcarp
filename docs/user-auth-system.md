# 用户认证与账户管理系统 — 技术交接文档

> **版本**：v2.1　|　**分支**：`feature/user-database-v2` + `fix/user-login`　|　**最后更新**：2026-06-02
>
> 本文档面向接手本系统后续维护或二次开发的工程师，完整描述用户认证与账户管理子系统的架构设计、技术选型、数据模型、API 契约、前端组件树、安全策略、测试方案与运维操作。
>
> 建议与以下文档配合阅读：
> - [`api-contract.md`](./api-contract.md) — 完整 HTTP 接口契约（§3.13–§3.19 为认证与用户端点，§3.11 为通知端点，§5 为社交端点）
> - [`usr_db.md`](./usr_db.md) — 最新 10 表数据库设计（`users` + `user_profile` 双表拆分）
> - [`project-guide.md`](./project-guide.md) — 后端整体架构与各模块职责
> - [`CLAUDE.md`](../CLAUDE.md) — 项目级开发指引（启动命令、目录结构、环境变量）

---

## 1. 系统目标与范围

### 1.1 解决的问题

本系统上线前，KnowCarp 仅支持单一硬编码管理员（`.env` 明文凭据 + JWT 固定 `role=admin`），无普通用户概念。社区互动（帖子、评论、点赞）中的 `user_id` 是前端自由生成的随机字符串（如 `web-def8f814`），无法追溯真实身份，也不存在用户资料、注册、权限分级等基础设施。

### 1.2 实现的能力

| 能力分类 | 具体功能 |
|----------|---------|
| 身份认证 | 用户注册（用户名+密码+显示名）、用户登录、JWT 签发与校验、令牌刷新 |
| 用户资料 | 显示名修改、邮箱/头像/简介字段（预留）、密码修改（需旧密码验证） |
| 角色鉴权 | visitor（未登录）/ user（已认证普通用户）/ admin（管理员）三级，服务端强制校验 |
| 管理员工具 | 用户列表（分页+搜索+状态筛选+角色筛选）、行内角色切换、禁用用户 |
| 社区集成 | 帖子/评论的 `author_name` 从 `users` 表实时解析，已登录用户发帖自动绑定真实 ID |
| 安全防护 | bcrypt 密码哈希（cost=12）、恒定时间比对防时序攻击、假 hash 防用户名枚举、IP 级登录限流 |

---

## 2. 架构概览

### 2.1 认证流程

```
┌─────────────────────────────────────────────────────────┐
│                        Client                           │
│  localStorage( token + user )  ←→  AuthGuard / useAuth │
└──────────────────────┬──────────────────────────────────┘
                       │  Authorization: Bearer <jwt>
                       ▼
┌─────────────────────────────────────────────────────────┐
│                  FastAPI Middleware                      │
│                                                         │
│  HTTPBearer → decode_token() → user_store.get_by_id()   │
│     │                    │                              │
│     ▼                    ▼                              │
│  get_current_user()   get_current_admin(user)           │
│  (any authenticated)  (requires role='admin')           │
└──────────────────────┬──────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────┐
│             Persistence (SQLite)                         │
│  users table  │  posts.author_user_id                   │
│  bcrypt hash  │  post_comments.author_name              │
└─────────────────────────────────────────────────────────┘
```

### 2.2 技术选型与依据

| 选型 | 方案 | 依据 |
|------|------|------|
| 密码哈希 | bcrypt (cost=12) | Python `bcrypt` 库跨平台预编译轮子，API 简洁；cost=12 为 2025 年 AWS/GCP 安全指南推荐值 |
| JWT 算法 | HS256 | 单服务部署，无需非对称密钥的复杂度；HMAC-SHA256 性能足够 |
| 令牌有效期 | access 8h / refresh 7d | access 覆盖一个工作日，refresh 覆盖一周避免频繁重新登录 |
| 状态管理 | useSyncExternalStore | 与项目现有 `settingsStore` 模式一致，不引入 zustand/redux 等额外依赖 |
| 数据库 | SQLite raw SQL | 与项目现有 `knowledge_store.py` / `post_store.py` / `conversation_store.py` 完全一致的 `_ensure_schema()` + dataclass 模式 |
| 限流存储 | 内存 dict + threading.Lock | 校园场景并发量低，无需 Redis；重启丢失可接受 |

### 2.3 两级鉴权依赖

```python
# 层级 1：任意已认证用户
def get_current_user(credentials: HTTPAuthorizationCredentials) -> UserRow:
    payload = decode_token(credentials.credentials)   # 验证签名 + 过期
    if payload["type"] != "access": raise 401         # 拒绝 refresh token
    user = user_store.get_by_id(int(payload["sub"]))  # 查库
    if user is None: raise 401                         # 用户已删除
    if user.status != "active": raise 403              # 已禁用
    return user

# 层级 2：管理员（层叠复用，不重复解码）
def get_current_admin(current_user: UserRow = Depends(get_current_user)) -> UserRow:
    if current_user.role != "admin": raise 403
    return current_user
```

使用者只需在端点函数签名中选择依赖：
- `Depends(get_current_user)` — 发帖、评论、点赞、查看个人资料
- `Depends(get_current_admin)` — 知识条目管理、审核队列、用户管理
- `Depends(get_optional_user)` — 浏览帖子详情（可选登录以支持 liked_by_me）

---

## 3. 数据模型

> **v1.1 架构变更**：原始单表 `users`（含 display_name/email/avatar/bio）已拆分为 `users`（认证字段：username/password/role/status）+ `user_profile`（展示与统计字段：nickname/avatar/bio/like_num/post_count 等）。详细 schema 见 [usr_db.md](./usr_db.md)。以下保留原始单表结构作为设计参考，实际表结构以 `usr_db.md` 和代码中 `_ensure_schema()` 为准。

### 3.1 users 表（v1.0 原始结构，已演进）

```sql
CREATE TABLE IF NOT EXISTS users (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    username     TEXT    NOT NULL UNIQUE,              -- 登录名，2-50 字符
    password     TEXT    NOT NULL,                     -- bcrypt $2b$12$... hash
    display_name TEXT    NOT NULL DEFAULT '',          -- 对外展示名
    email        TEXT    DEFAULT '',                   -- 邮箱（预留，当前不可验证）
    avatar       TEXT    DEFAULT '',                   -- 头像 URL（预留）
    role         TEXT    NOT NULL DEFAULT 'user'
                 CHECK(role IN ('user', 'admin')),
    bio          TEXT    DEFAULT '',                   -- 个人简介（预留）
    status       TEXT    NOT NULL DEFAULT 'active'
                 CHECK(status IN ('active', 'disabled')),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username);
```

### 3.2 字段说明

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | INTEGER | PK, AUTOINCREMENT | 用户唯一标识，同时也是 JWT `sub` 和帖子 `author_user_id` |
| `username` | TEXT | UNIQUE, NOT NULL | 登录名，前端校验 2-50 字符 |
| `password` | TEXT | NOT NULL | bcrypt hash，永不明文存储 |
| `display_name` | TEXT | DEFAULT '' | 对外展示的名字，帖子/评论的作者名优先使用此字段 |
| `email` | TEXT | DEFAULT '' | 预留字段，当前注册流程不支持邮箱验证 |
| `avatar` | TEXT | DEFAULT '' | 预留字段，前端当前使用首字母头像 |
| `role` | TEXT | CHECK(user/admin) | 服务端强制校验的角色，不信任客户端声明 |
| `bio` | TEXT | DEFAULT '' | 预留字段 |
| `status` | TEXT | CHECK(active/disabled) | 软删除机制，禁用后无法登录 |
| `created_at` | TEXT | DEFAULT datetime('now') | ISO 8601 格式，SQLite 无时区 |
| `updated_at` | TEXT | DEFAULT datetime('now') | 每次 UPDATE 时须手动更新 |

### 3.3 管理员初始化

`UserStore.ensure_admin()` 在 FastAPI `lifespan` 启动事件中调用，逻辑：

1. 读取 `.env` 中 `ADMIN_USERNAME` / `ADMIN_PASSWORD`
2. 若 `ADMIN_PASSWORD` 为空 → 跳过
3. 若 users 表中已存在该用户名 → 更新密码（bcrypt 重新哈希）并确保 role='admin'、status='active'
4. 若不存在 → `INSERT` 新管理员行，`display_name='管理员'`

这保证了：
- 首次部署：管理员自动创建
- 密码变更：修改 `.env` + 重启即生效
- 向后兼容：旧 `.env` 中的明文密码在首次启动时自动哈希化

---

## 4. API 接口规范

> 完整契约见 [`api-contract.md`](./api-contract.md) §3.12–§3.18，此处仅列关键设计决策。

### 4.1 认证端点

#### `POST /auth/register` — 用户注册

```
请求：{ "username": "alice", "password": "secret123", "display_name": "Alice" }
响应 201：
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "user": {
    "id": 2, "username": "alice", "display_name": "Alice",
    "avatar": "", "role": "user", "created_at": "2026-05-26T..."
  }
}
```

- 注册成功即自动登录（直接返回 JWT，无需再调 `/auth/login`）
- `409` 用户名已被注册
- `422` 字段校验失败（username < 2 字符 或 password < 6 字符）

#### `POST /auth/login` — 用户登录

登录流程（v2 统一认证）：
1. **users 表** — bcrypt 验证密码 → 成功则返回 JWT (access + refresh)
2. **管理员也可通过此端点登录** — 管理员只是 `role='admin'` 的普通用户，不再被拦截
3. **均不匹配** — 执行假 bcrypt hash（防用户枚举）→ 返回 401

> **v2 变更**：移除了 `.env` 明文比对兼容路径。`.env` 中的 `ADMIN_USERNAME`/`ADMIN_PASSWORD` 仅在服务器启动时（`ensure_admin()`）用于引导创建或同步管理员账户到数据库，运行时所有登录请求均通过数据库 bcrypt 校验。

安全特性：
- 用户不存在时对固定假密码执行完整 bcrypt 比对，使响应时间与失败登录一致
- 登录失败调用 `login_limiter.record_failure(ip)`，5 次后返回 `429`
- 错误消息包含剩余尝试次数
- 两条登录路径（`/auth/login` 和 `/admin/login`）均按 IP 限流

#### `POST /admin/login` — 管理员登录

- 独立的管理员登录入口，仅放行 `role='admin'` 的用户
- 通过数据库 bcrypt 校验（不再读 `.env`）
- 非管理员用户凭据正确也返回 401（防角色枚举）
- 返回完整的 `AuthResponse`（access_token + refresh_token + user）

#### `POST /auth/refresh` — 刷新令牌（v2 轮转）

```
请求：{ "refresh_token": "eyJ..." }
响应 200：{ "access_token": "eyJ...", "token_type": "bearer", "refresh_token": "eyJ..." }
```

- 校验 `payload["type"] == "refresh"`
- 校验用户仍存在且 status='active'
- 每次调用签发新 access token 和新 refresh token（令牌轮转），前端应替换存储的旧 refresh token

### 4.2 用户端点

| 方法 | 路径 | 请求体 | 响应 | 说明 |
|------|------|--------|------|------|
| `GET` | `/users/me` | — | `UserPublic` | 当前登录用户完整资料 |
| `PUT` | `/users/me` | `{ display_name?, email?, avatar?, bio? }` | `UserPublic` | 部分更新，所有字段可选 |
| `PUT` | `/users/me/password` | `{ old_password, new_password }` | `{ message }` | 需验证旧密码，新旧不可相同 |
| `GET` | `/users/{id}/public` | — | `UserPublic` | 无需登录，仅返回活跃用户 |

### 4.3 管理员用户管理端点

全部需要 `Authorization: Bearer <admin_token>`，非管理员返回 `403`。

| 方法 | 路径 | 查询参数 | 说明 |
|------|------|---------|------|
| `GET` | `/admin/users` | `page, page_size, search, status, role` | 分页列表，search 匹配 username 或 display_name |
| `GET` | `/admin/users/{id}` | — | 用户详情 |
| `PUT` | `/admin/users/{id}` | body: `{ role?, status?, display_name? }` | 编辑用户，不能禁用自己 |
| `DELETE` | `/admin/users/{id}` | — | 软删除（设 status='disabled'），不能禁用自己 |

---

## 5. 安全设计

### 5.1 密码安全

| 机制 | 实现位置 | 说明 |
|------|---------|------|
| bcrypt 哈希 | `auth/password.py:hash_password()` | cost=12，每次哈希随机加盐 |
| 恒定时间比对 | `auth/password.py:verify_password()` | `secrets.compare_digest()` 而非 `==`，防御时序侧信道 |
| 防用户枚举 | `auth/password.py:fake_verify()` | 查询不到用户时对预计算的假 bcrypt hash 执行完整比对 |
| 假 hash 预计算 | `auth/password.py:_FAKE_HASH` | 模块加载时计算一次，全局复用 |

### 5.2 登录限流

| 机制 | 实现位置 | 说明 |
|------|---------|------|
| IP 级别计数 | `auth/rate_limit.py:LoginRateLimiter` | 内存 dict，threading.Lock 保护 |
| 窗口 | 15 分钟滑动窗口 | `_prune()` 每次操作时清理过期记录 |
| 阈值 | 5 次 | 超出返回 `429 Too Many Requests` |
| 成功重置 | `record_success()` | 登录成功后清除该 IP 的失败记录 |

### 5.3 JWT 安全

| 项目 | 配置 |
|------|------|
| 算法 | HS256 |
| 密钥 | `JWT_SECRET` 环境变量，默认 `knowcarp-jwt-secret-2026`（开发用） |
| access token 有效期 | `JWT_EXPIRE_MINUTES`，默认 480 分钟（8 小时） |
| refresh token 有效期 | 固定 7 天 |
| token 类型校验 | `payload["type"]` 必须为 `"access"` 或 `"refresh"`，交叉使用拒绝 |
| 声明要求 | `decode_token()` 强制验证 `exp`、`sub`、`type` 三个声明 |

### 5.4 服务端强制鉴权

- `role` 字段存储在数据库，JWT 中的 `role` 仅用于前端 UI 判断（显示/隐藏管理入口）
- 所有管理员端点使用 `get_current_admin` = `get_current_user` + role 检查，不信任客户端传来的 role
- 社区互动（发帖/评论/点赞）的 `user_id` 已全部改用 `get_current_user` 从 JWT 提取，不再接受客户端传参（读端点除外，向后兼容旧查询参数）

---

## 6. 前端架构

### 6.1 组件树

```
App (ToastProvider)
├── /login    → [待实现] LoginPage         (独立，无导航栏)
├── /register → [待实现] RegisterPage      (独立，无导航栏)
└── MainLayout (顶部导航栏)
    ├── AdminIcon (仅管理员可见，独立按钮，非 UserMenu 内)
    ├── NotificationBell (已登录可见，未读徽章 + 下拉面板)
    ├── UserMenu  (已登录) / 登录按钮 (未登录)
    │   ├── 个人资料 → [待实现] /profile
    │   └── 退出登录
    ├── 主题切换按钮
    └── Outlet
        ├── /chat                   → ChatPage
        ├── /posts                  → PostsPage
        ├── /settings               → SettingsPage
        ├── /notification           → NotificationPage
        ├── /settings/notification  → NotificationSettingsPage
        ├── /profile                → [待实现] ProfilePage (AuthGuard)
        └── /admin                  → AdminPage   (AuthGuard requireAdmin)
            └── Sidebar: 知识条目 / 审核队列 / 用户管理 / 爬虫管理
```

### 6.2 状态管理

```
authStore.ts (useSyncExternalStore 模式)
  │
  ├── localStorage['knowcarp.auth'] ← { token, user: { id, username, displayName, avatar, role, createdAt } }
  │
  ├── login(token, user)  → 同时写入内存 + localStorage + 通知所有 useAuth() 订阅者
  ├── logout()            → 清除
  ├── updateUser(partial) → 本地更新（无需重新登录，配合 PUT /users/me 使用）
  └── getToken()          → 非响应式读取（供 API 层 authHeaders 使用）
      │
      ▼
  useAuth() hook
    ├── isAuthenticated, isAdmin
    ├── userId, username, displayName, avatar  (派生字段)
    ├── login(username, password)  → 调用 loginApi → login(token, user)
    ├── register(username, password, displayName?) → 调用 registerApi → login(token, user)
    └── logout()  → clearAuth → navigate('/chat')
```

### 6.3 路由守卫

```typescript
// AuthGuard.tsx
function AuthGuard({ children, requireAdmin = false }) {
  if (!isAuthenticated) return <Navigate to="/login" />
  if (requireAdmin && !isAdmin) return <Navigate to="/chat" />
  return children
}
```

- `/profile`：`<AuthGuard>`（默认 requireAdmin=false，仅需登录）
- `/admin`：`<AuthGuard requireAdmin>`

### 6.4 PostsPage 用户身份集成

```typescript
// PostsPage.tsx — 已登录用真实 ID，未登录用访客 ID
const { userId: authUserId, isAuthenticated } = useAuth()
const effectiveUserId = isAuthenticated && authUserId != null
  ? String(authUserId)    // 真实用户 ID → 后端查 users 表解析 display_name
  : settings.userId        // 访客 ID（游客-xxx）
```

---

## 7. 后端模块详解

### 7.1 `backend/app/auth/password.py`

```python
def hash_password(password: str) -> str:
    return hashpw(password.encode("utf-8"), gensalt(rounds=12)).decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        new_hash = hashpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
        return secrets.compare_digest(new_hash, hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False

def fake_verify() -> None:
    """用户不存在时调用此函数，消耗与正常验证相同的时间"""
    verify_password("__dummy_input__", _FAKE_HASH)
```

参考来源：
- `fastapi/full-stack-fastapi-template` — `secrets.compare_digest` + 假 hash 防枚举模式
- `calchiwo/auth-system-from-scratch` — bcrypt cost factor 调优

### 7.2 `backend/app/auth/jwt.py`

```python
def create_access_token(user_id: int, username: str, role: str) -> str:
    payload = {
        "sub": str(user_id),    # JWT 标准 subject
        "username": username,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

def create_refresh_token(user_id: int) -> str:
    # sub=user_id, type="refresh", exp=+7d

def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm],
                      options={"require": ["exp", "sub", "type"]})
```

### 7.3 `backend/app/persistence/user_store.py`

遵循项目既有模式：
- 类 `UserStore`，模块级单例 `user_store = UserStore()`
- `_ensure_schema()` 幂等建表
- `_connect()` 返回 `sqlite3.Connection`，启用 WAL + 外键
- `UserRow` 为 `frozen=True` dataclass，提供类型安全

关键方法：
- `create(username, password, display_name, email, role)` → `UserRow`，密码自动 bcrypt 哈希
- `get_by_id(id)` / `get_by_username(username)` → `UserRow | None`
- `update(id, **kwargs)` → `bool`，仅允许白名单字段
- `list(page, page_size, search, status, role)` → `(list[UserRow], total)`
- `delete(id)` → `bool`，软删除（设 status='disabled'）
- `ensure_admin()` → 从 `.env` 同步管理员

### 7.4 `backend/app/auth/rate_limit.py`

```python
class LoginRateLimiter:
    MAX_ATTEMPTS = 5
    WINDOW_SECONDS = 15 * 60  # 15 分钟

    def record_failure(self, ip: str) -> int:  # 返回剩余尝试次数
    def record_success(self, ip: str) -> None:  # 清除记录
    def is_blocked(self, ip: str) -> bool:       # 是否被锁定
```

线程安全：`threading.Lock` 保护 `_attempts: dict[str, list[float]]`。
过期清理：每次操作时 `_prune()` 清理窗口外记录。

---

## 8. 测试

### 8.1 后端测试

| 测试文件 | 测试数量 | 覆盖范围 |
|---------|---------|---------|
| `tests/test_password.py` | 6 | 哈希/验证/加盐/无效 hash/fake_verify |
| `tests/test_user_store.py` | 23 | JWT 签发解码 + UserStore CRUD + ensure_admin |
| `tests/test_auth_endpoints.py` | 14 | 注册/登录/me/refresh 端点 |
| `tests/test_user_endpoints.py` | 10 | 个人资料 CRUD + 密码修改 + 公开资料 |
| `tests/test_admin_users.py` | 10 | 管理员用户列表/详情/编辑/禁用 |

运行：
```bash
pytest tests/test_password.py tests/test_user_store.py tests/test_auth_endpoints.py tests/test_user_endpoints.py tests/test_admin_users.py -v
```

### 8.2 前端测试

前端测试覆盖 `authStore`、`useAuth` 和组件渲染。运行：
```bash
cd frontend && npx vitest run
```

### 8.3 测试注意

- `test_auth_endpoints.py` / `test_user_endpoints.py` / `test_admin_users.py` 直接打真实开发数据库，使用 UUID 后缀避免用户名冲突。如需隔离环境，可设 `APP_SQLITE_PATH` 指向临时文件。
- `test_user_store.py` 使用临时 SQLite 文件，测试结束自动清理。

---

## 9. 运维指南

### 9.1 首次部署检查清单

- [ ] `.env` 中设置 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`（仅启动时引导用，运行时走 DB bcrypt 校验）
- [ ] `.env` 中设置 `JWT_SECRET`（生产环境务必更换默认值）
- [ ] 启动后端，确认日志无 `admin account sync failed`
- [ ] 访问 `/login` 或 `/admin/login`，用管理员凭据登录（两条路径均可）
- [ ] 确认头部出现 AdminIcon，可进入 `/admin`

### 9.2 添加新管理员

**方式一（推荐）：管理后台操作**
1. 让目标用户先通过 `/register` 注册
2. 管理员进入 `/admin` → 用户管理 → 在目标用户行将角色下拉从"用户"切换为"管理员"

**方式二：直接操作数据库**
```sql
UPDATE users SET role = 'admin', updated_at = datetime('now') WHERE username = '目标用户名';
```

### 9.3 重置管理员密码

**方式一（推荐）：管理后台操作**
管理员进入 `/admin` → 用户管理 → 找到 admin 用户 → 通过编辑功能修改密码（密码会自动 bcrypt 哈希化）。

**方式二：修改 `.env` 并重启**
修改 `.env` 中 `ADMIN_PASSWORD`，重启服务。`ensure_admin()` 在 lifespan 中自动将新密码 bcrypt 哈希化后同步到数据库。

> **v2 说明**：`.env` 密码仅用于启动引导。运行时不读取 `.env` —— 管理员登录、普通登录均通过数据库 bcrypt 校验。运行时修改管理员密码应通过管理后台或直接操作数据库。

### 9.4 清理测试数据

测试运行会在数据库留下大量用户。清理方式：

```sql
-- 清理模式匹配的测试用户
DELETE FROM users WHERE username LIKE 't_%'
   OR username LIKE 'up_%'
   OR username LIKE 'au_%'
   OR username LIKE 'testuser%';
```

### 9.5 数据库备份

```bash
cp data/state/knowcarp.sqlite3 "data/state/knowcarp_backup_$(date +%Y%m%d).sqlite3"
```

备份文件包含 users、conversations、posts、knowledge_entries 等全部业务数据。

---

## 10. 已知局限与改进方向

| 局限 | 影响 | 建议改进 |
|------|------|---------|
| 注册无需邮箱验证 | 可注册任意用户名 | 接入学校邮箱验证或统一认证（CAS/OAuth） |
| refresh token 无轮换 | 单个 refresh token 可反复使用 | 实现 refresh token rotation，每次换新 |
| 限流为内存存储 | 服务重启后计数清零 | 高并发场景迁移到 Redis |
| 无密码重置流程 | 忘记密码需管理员介入 | 实现邮箱验证码重置 |
| 头像为预留字段 | 前端仅显示首字母 | 接入对象存储 + 图片上传 |
| 社区读端点仍接受 `?user_id=` 查询参数 | 读操作未强制 JWT | 渐进迁移，读端点改为 `get_optional_user` |
| 对话记录未绑定用户 | `conversations.user_id` 仍是访客 ID | 对话记录改为 JWT 提取用户身份 |

---

## 11. 参考仓库

本系统在设计过程中参考了以下开源仓库的架构模式与安全实践：

| 仓库 | 参考内容 |
|------|---------|
| [`fastapi/full-stack-fastapi-template`](https://github.com/fastapi/full-stack-fastapi-template) | 密码安全（恒定时间比对、假 hash 防枚举）、路由守卫模式 |
| [`fastapi-users/fastapi-users`](https://github.com/fastapi-users/fastapi-users) | Router 组织方式、JWT Strategy 配置、UserManager 依赖注入 |
| [`minsh30/Auth-RBAC-API`](https://github.com/minsh30/Auth-RBAC-API) | User 模型字段设计、RBAC 两级依赖注入、SQLite JWT 模式 |
| [`calchiwo/auth-system-from-scratch`](https://github.com/calchiwo/auth-system-from-scratch) | SQLite CRUD 模式、bcrypt/Argon2id 选择 |
| [`lobehub/lobe-chat`](https://github.com/lobehub/lobe-chat) | Auth Store 接口设计、LobeUser 数据结构、StoreUpdater 解耦模式 |
| [`ant-design/pro-components`](https://github.com/ant-design/pro-components) | LoginForm 布局结构、Account Settings 卡片分区布局 |
