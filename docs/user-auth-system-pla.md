# 登录系统 & 用户系统 — 开发计划

> 状态：草稿 | 日期：2026-05-25 | 作者：Claude Code

---

## 1. 现状分析

### 1.1 已有部分

| 组件 | 位置 | 说明 |
|------|------|------|
| 单管理员凭校验 | `backend/app/auth/admin.py` | `verify_admin()` 明文比对 `.env` 中的用户名密码 |
| JWT 签发/解码 | `backend/app/auth/jwt.py` | 始终写入 `"role": "admin"`，无刷新令牌 |
| 登录端点 | `backend/app/api/endpoints/auth.py` | `POST /auth/login` + `GET /auth/me` |
| 管理员依赖注入 | `backend/app/api/dependencies.py` | `get_current_admin()` 拒绝 role != "admin" 的令牌 |
| 认证配置 | `backend/app/config.py` | 5 项：用户名、密码、密钥、算法、过期时间 |
| 认证模型 | `backend/app/models/schemas.py` | `LoginRequest / LoginResponse / UserInfoResponse` |
| 前端认证 Store | `frontend/src/features/auth/authStore.ts` | token + username + role → localStorage |
| 前端 Auth Hook | `frontend/src/features/auth/useAuth.ts` | isAuthenticated / isAdmin / login / logout |
| 前端路由守卫 | `frontend/src/features/auth/AuthGuard.tsx` | 仅保护 `/admin` |
| 前端登录页 | `frontend/src/pages/LoginPage.tsx` | 标题"管理员登录"，仅面向管理员 |

### 1.2 核心缺陷

1. **无用户数据表** — SQLite 中没有 `users` 表，没有 `user_store.py`。
2. **无注册流程** — 没有 `POST /auth/register`，没有前端注册页。
3. **无密码哈希** — 管理员密码明文存储在 `.env`，整个项目未使用 bcrypt/passlib。
4. **角色硬编码** — JWT 永远写入 `role: "admin"`，不存在普通用户角色。
5. **仅有管理员中间件** — 缺少 `get_current_user()`，无法区分"已认证"与"管理员"。
6. **user_id 未认证** — 帖子、评论、点赞、对话中的 `user_id` 是前端随意传递的字符串，没有与 JWT 绑定，可被任意冒充。
7. **无用户资料** — 没有显示名、邮箱、头像等字段。`post_store.py` 注释明确写道"until real user profiles exist"。
8. **无令牌刷新机制** — JWT 8 小时后直接过期，无法续期。
9. **无密码管理** — 没有修改密码、忘记密码流程。
10. **前端仅管理员可用** — 登录页只写"管理员登录"，没有普通用户登录/注册入口。

---

## 2. 目标范围

### 2.1 核心目标（Phase 1-3，必须完成）

- 普通用户可以注册账户并登录
- 登录后获得 JWT，前端根据角色区分 UI
- 用户有基本资料（用户名、显示名、头像）
- 社区互动（帖子、评论、点赞）绑定真实用户身份
- 聊天对话与用户绑定
- 管理员可以查看和管理用户

### 2.2 扩展目标（Phase 4-5，按需推进）

- 邮箱验证
- 密码重置
- JWT 刷新令牌
- OAuth 第三方登录（学校统一认证）

---

## 3. 架构设计

### 3.1 用户角色模型

```
┌────────────┐     ┌──────────┐     ┌───────────┐
│  visitor   │────▶│   user   │────▶│   admin   │
│  (未登录)  │     │ (已认证)  │     │ (管理员)   │
└────────────┘     └──────────┘     └───────────┘
   - 浏览首页       - 使用 AI 问答    - 管理知识库
   - 浏览帖子       - 发帖/评论/点赞  - 审核用户贡献
   - 查看知识库     - 个人中心        - 用户管理
                                       - 爬虫管理
```

### 3.2 认证流程

```
注册:  Client → POST /auth/register {username, password, display_name}
              → bcrypt(password) → INSERT users → 返回 JWT

登录:  Client → POST /auth/login {username, password}
              → SELECT users WHERE username → bcrypt.verify(password, hash)
              → JWT {sub: user_id, username, role}
              → 返回 {access_token, user}

鉴权:  Client → Authorization: Bearer <token>
              → get_current_user() 解码 → 注入 request.current_user
              → get_current_admin()  解码 + 检查 role == "admin"
```

### 3.3 依赖注入层次

```python
# 新架构：两个层次的鉴权依赖

# 层次 1：仅要求已登录（user 或 admin 均可）
def get_current_user(token) -> UserRow:
    """解码 JWT，从数据库加载用户。任意已认证用户。"""

# 层次 2：要求管理员
def get_current_admin(user = Depends(get_current_user)) -> UserRow:
    """检查 user.role == 'admin'，否则 403。"""
```

### 3.4 现有 user_id 迁移策略

当前帖子/评论/对话中的 `user_id` 是自由文本。迁移后：

- 新增 API 端点从 JWT 中提取 `user_id`，不再从请求体/查询参数中获取
- 老数据中的自由文本 `user_id` 保留（向后兼容），但标记为 `source: 'legacy'`
- 新产生的数据 `user_id` 必须是合法用户 ID（外键约束）

---

## 4. 数据模型

### 4.1 SQLite users 表

```sql
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT    NOT NULL UNIQUE,
    password    TEXT    NOT NULL,              -- bcrypt hash
    display_name TEXT   NOT NULL DEFAULT '',   -- 显示名
    email       TEXT    DEFAULT '',            -- 邮箱（可选）
    avatar      TEXT    DEFAULT '',            -- 头像 URL / data URI
    role        TEXT    NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'admin')),
    bio         TEXT    DEFAULT '',            -- 个人简介
    status      TEXT    NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'disabled')),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
```

### 4.2 初始管理员

系统启动/首次运行时，自动从 `.env` 中的 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 创建或同步管理员账户（bcrypt 哈希化，不再明文存储）。

### 4.3 Pydantic Schema 设计

```python
# 请求
class UserRegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=50)
    password: str = Field(min_length=6, max_length=100)
    display_name: str = Field(default='', max_length=50)

class UserLoginRequest(BaseModel):   # 与现有 LoginRequest 合并
    username: str
    password: str

class UserUpdateRequest(BaseModel):
    display_name: Optional[str] = None
    email: Optional[str] = None
    avatar: Optional[str] = None
    bio: Optional[str] = None

class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=6, max_length=100)

# 响应
class UserPublic(BaseModel):
    id: int
    username: str
    display_name: str
    avatar: str
    role: str
    created_at: str

class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic
```

---

## 5. API 端点

### 5.1 认证端点（修改现有 + 新增）

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| `POST` | `/auth/register` | 无 | 用户注册 |
| `POST` | `/auth/login` | 无 | 用户/管理员登录（修改现有点，支持普通用户） |
| `GET` | `/auth/me` | user | 获取当前用户信息 |

### 5.2 用户端点（新增）

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| `GET` | `/users/me` | user | 当前用户完整资料 |
| `PUT` | `/users/me` | user | 更新个人资料 |
| `PUT` | `/users/me/password` | user | 修改密码 |
| `GET` | `/users/{id}/public` | 无 | 查看他人公开资料 |

### 5.3 管理端点（新增）

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| `GET` | `/admin/users` | admin | 用户列表（分页、搜索） |
| `GET` | `/admin/users/{id}` | admin | 查看用户详情 |
| `PUT` | `/admin/users/{id}` | admin | 编辑用户（角色、状态） |
| `DELETE` | `/admin/users/{id}` | admin | 禁用/删除用户 |

### 5.4 现有端点修改

所有需要 `user_id` 的社区端点（帖子、评论、点赞、事件），改为从 JWT 中提取 `user_id`，不再从请求体/查询参数接收：

```python
# 旧
@router.post("/posts")
def create_post(data: PostCreate, user_id: str = Query(...)):
    ...

# 新
@router.post("/posts")
def create_post(data: PostCreate, current_user = Depends(get_current_user)):
    user_id = current_user.id  # 来自 JWT，不可伪造
    ...
```

---

## 6. 前端设计

### 6.1 页面结构变更

```
/login          — 登录页（改造：同时支持管理员和普通用户登录）
/register       — 注册页（新增）
/chat           — AI 问答（可选登录，登录后与历史记录绑定）
/bbs            — 论坛（发帖/评论需登录）
/settings       — 个人设置（新增或扩展现有设置页）
/admin          — 管理后台（管理员专享，已有）
```

### 6.2 认证状态层级

```
未登录 (visitor)
  ├── 可浏览首页、帖子、知识库
  ├── 不可发帖/评论/点赞 → 提示登录
  └── 顶部导航显示"登录"按钮

已登录 (user)
  ├── 可使用全部功能
  ├── 顶部导航显示用户头像 + 下拉菜单（个人中心、设置、退出）
  └── 如果 role == 'admin'，额外显示"管理后台"入口

已登录 (admin)
  ├── 同 user 全部权限
  └── 额外：管理后台入口 + 用户管理页面
```

### 6.3 组件树变更

```
App
├── ToastProvider          (已有)
├── AuthProvider           (新增 or 增强现有)
│   ├── MainLayout         (已有，需改造导航栏用户区域)
│   │   ├── ChatPage
│   │   ├── PostsPage
│   │   └── SettingsPage   (新增用户设置面板)
│   ├── LoginPage          (已有，需改造)
│   ├── RegisterPage       (新增)
│   └── AdminPage          (已有)
```

### 6.4 关键 UI 组件

- **UserMenu** — 顶部导航用户头像 + 下拉菜单
- **RegisterForm** — 注册表单（用户名、密码、确认密码、显示名）
- **LoginForm** — 改造为通用登录（不限于管理员）
- **ProfilePanel** — 用户设置页（修改资料、改密码）
- **UserAvatar** — 可复用头像组件（支持 fallback 首字母）

---

## 7. 实现阶段

### Phase 1 — 后端用户基础设施（预计 2-3h）

- [ ] 添加 `bcrypt`/`passlib` 依赖到 `pyproject.toml`
- [ ] 新增 `backend/app/persistence/user_store.py`
  - `create_user()`, `get_user_by_username()`, `get_user_by_id()`, `update_user()`, `list_users()`, `delete_user()`
  - `_ensure_schema()` 建表
  - `ensure_admin_user()` — 首次启动从 env 同步管理员
- [ ] 新增 `backend/app/models/schemas.py` 用户相关 Schema
- [ ] 修改 `backend/app/auth/jwt.py` — 支持 `user_id` + `role` 动态写入
- [ ] 新增 `backend/app/auth/password.py` — `hash_password()` / `verify_password()`
- [ ] 单元测试 `tests/test_user_store.py`

### Phase 2 — 后端 API 端点（预计 2-3h）

- [ ] 新增 `backend/app/api/endpoints/users.py` — 用户资料 CRUD
- [ ] 修改 `backend/app/api/endpoints/auth.py` — 注册 + 改造登录
- [ ] 修改 `backend/app/api/dependencies.py` — 新增 `get_current_user()`，重构 `get_current_admin()`
- [ ] 新增 `backend/app/api/endpoints/admin_users.py` — 管理员用户管理
- [ ] 修改社区端点 — user_id 绑定 JWT
- [ ] 单元测试全部新端点

### Phase 3 — 前端用户系统（预计 3-4h）

- [ ] 改造 `authStore.ts` — 存储完整 user 对象（id, username, displayName, avatar, role）
- [ ] 新增注册页面 `RegisterPage.tsx`
- [ ] 改造登录页面 `LoginPage.tsx` — 支持普通用户登录 + 跳转注册链接
- [ ] 新增 `UserMenu.tsx` — 顶部导航用户头像 + 下拉菜单
- [ ] 改造 `MainLayout.tsx` — 未登录显示"登录"按钮，已登录显示 UserMenu
- [ ] 新增个人设置页 — 修改资料 + 改密码
- [ ] 发帖/评论区域 — 未登录时禁用并提示

### Phase 4 — 前端管理员用户管理（预计 1-2h）

- [ ] 管理后台新增"用户管理"Tab
- [ ] 用户列表（搜索、分页、状态筛选）
- [ ] 用户编辑/禁用操作

### Phase 5 — 加固与优化（预计 1-2h）

- [ ] JWT 刷新令牌机制
- [ ] 登录限流（防暴力破解）
- [ ] 前后端联调测试
- [ ] `docs/api-contract.md` 更新

---

## 8. 安全要点

| 项目 | 方案 |
|------|------|
| 密码存储 | bcrypt（cost factor ≥ 12），永不存明文 |
| 密码传输 | 仅通过 HTTPS（生产环境），POST body |
| JWT 密钥 | 生产环境使用随机 256-bit secret，不硬编码 |
| 令牌过期 | access_token 8h，refresh_token 7d |
| 登录限流 | 单 IP 5 次失败锁定 15 分钟 |
| SQL 注入 | 全部使用参数化查询（已有模式） |
| 用户 ID 绑定 | 社区操作 user_id 从 JWT 提取，不接受客户端传参 |
| 角色校验 | 服务端强制检查，不信任客户端 role 声明 |

---

## 9. 文件变更清单

### 后端新增
- `backend/app/persistence/user_store.py`
- `backend/app/auth/password.py`
- `backend/app/api/endpoints/users.py`
- `backend/app/api/endpoints/admin_users.py`
- `tests/test_user_store.py`
- `tests/test_auth_endpoints.py`
- `tests/test_user_endpoints.py`

### 后端修改
- `backend/app/config.py` — 新增用户系统配置项
- `backend/app/models/schemas.py` — 新增用户 Schema
- `backend/app/auth/jwt.py` — 动态角色 + user_id
- `backend/app/auth/admin.py` — 改为从数据库校验
- `backend/app/api/dependencies.py` — 新增 get_current_user
- `backend/app/api/endpoints/auth.py` — 注册 + 改造登录
- `backend/app/api/routes.py` — 注册新路由
- `backend/app/persistence/post_store.py` — user_id 绑定
- `backend/app/persistence/conversation_store.py` — user_id 绑定
- `pyproject.toml` — 添加 bcrypt 依赖
- `.env.example` — 新增用户系统配置项

### 前端新增
- `frontend/src/pages/RegisterPage.tsx`
- `frontend/src/components/UserMenu.tsx`
- `frontend/src/components/UserAvatar.tsx`
- `frontend/src/features/user/` — 用户相关 hooks/types

### 前端修改
- `frontend/src/features/auth/authStore.ts`
- `frontend/src/features/auth/useAuth.ts`
- `frontend/src/pages/LoginPage.tsx`
- `frontend/src/layout/MainLayout.tsx`
- `frontend/src/App.tsx`

### 文档
- `docs/api-contract.md` — 新增认证 + 用户 API 章节
- `docs/user-auth-system-plan.md` — 本文档

---

## 10. 风险与注意事项

1. **现有数据兼容** — 帖子/评论/对话中已有的自由文本 `user_id` 需要保留，新逻辑仅对新数据生效。
2. **管理员初始化** — 首次部署时从 `.env` 自动创建管理员账户，保证向后兼容。
3. **前端渐进增强** — 社区功能可以先保持"可选登录"，不强制要求登录即可浏览，仅写操作需要登录。
4. **测试覆盖** — 每个 Phase 完成后跑全量测试，确保不破坏现有功能（当前 80 个前端测试 + 后端测试）。

---

## 11. 参考仓库调研

> 调研日期：2026-05-25。以下仓库均为 GitHub 开源项目，可参考架构、直接复用代码片段或作为设计范本。

### 11.1 总览

| 仓库 | Stars | 可复用度 | 适用层 | 许可证 |
|------|-------|---------|--------|--------|
| `fastapi-users/fastapi-users` | 6.1k | 高（架构参考 + 部分代码） | 后端 | MIT |
| `fastapi/full-stack-fastapi-template` | 35.7k | 高（安全实践 + API 设计） | 全栈 | MIT |
| `calchiwo/auth-system-from-scratch` | ~100 | 中（安全文档 + sqlite 模式） | 后端 | MIT |
| `minsh30/Auth-RBAC-API` | ~50 | 高（轻量 RBAC + SQLite） | 后端 | MIT |
| `ant-design/pro-components` | 4.1k | 高（登录/注册表单组件） | 前端 | MIT |
| `lobehub/lobe-chat` | 60k+ | 高（Auth Store 架构模式） | 前端 | Apache 2.0 |
| `justb4/fastapi-users-starter` | ~200 | 中（FastAPI-Users + SQLite 模板） | 后端 | MIT |

---

### 11.2 `fastapi-users/fastapi-users` — 后端用户管理库

- **仓库**：https://github.com/fastapi-users/fastapi-users
- **文档**：https://fastapi-users.github.io/fastapi-users/12.1/
- **状态**：维护模式（安全更新持续，但不加新功能）

**核心能力**：
- 开箱即用的 Router：`get_register_router()` / `get_auth_router()` / `get_reset_password_router()` / `get_verify_router()`
- 支持 SQLAlchemy + SQLite（`sqlite+aiosqlite:///`）
- JWT 或 Cookie 会话可选，Bearer token 传输
- 用户模型支持 int UUID 主键
- 密码哈希、邮箱验证、密码重置全部内置

**可复用部分**：

```python
# 1. User 模型基类 — 直接继承可获得 id, email, hashed_password, is_active 等字段
from fastapi_users.db import SQLAlchemyBaseUserTable

class User(SQLAlchemyBaseUserTable[int], Base):
    # 追加自定义字段
    display_name: Mapped[str] = mapped_column(String(50), default='')
    role: Mapped[str] = mapped_column(String(20), default='user')
    avatar: Mapped[str] = mapped_column(String(500), default='')

# 2. JWT Strategy — 参考其 lifetime_seconds 和 secret 管理模式
from fastapi_users.authentication import JWTStrategy
def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(secret=settings.jwt_secret, lifetime_seconds=28800)

# 3. get_user_manager 依赖注入模式
async def get_user_manager(user_db=Depends(get_user_db)):
    yield UserManager(user_db)
```

**对本项目的适用性**：由于 KnowCarp 使用 raw SQL（非 ORM），不适合直接安装 fastapi-users。但以下模式可以直接借用：
- Router 组织方式（register / login / me 三件套）
- UserManager 依赖注入模式
- JWT Strategy 配置模式
- 密码哈希 + 验证的 helper 函数

---

### 11.3 `fastapi/full-stack-fastapi-template` — 全栈模板（FastAPI 官方）

- **仓库**：https://github.com/fastapi/full-stack-fastapi-template
- **作者**：Sebastián Ramírez（FastAPI 创始人）
- **技术栈**：FastAPI + React + TypeScript + PostgreSQL + Docker

**核心安全实践（可直接照搬）**：

```python
# 1. 恒定时间密码比对 — 防止时序攻击
import secrets
def verify_password(plain: str, hashed: str) -> bool:
    return secrets.compare_digest(get_password_hash(plain), hashed)

# 2. 用户不存在时也执行 hash — 防止邮箱枚举攻击
def authenticate(username: str, password: str) -> User | None:
    user = get_user_by_username(username)
    if not user:
        # 对假密码执行 hash，消耗相同时间
        get_password_hash("dummy-for-timing")
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user

# 3. 密码哈希自动升级 — 登录时若检测到旧算法，自动 re-hash
if pwd_context.needs_rehash(user.hashed_password):
    user.hashed_password = get_password_hash(password)
    update_user(user)
```

**前端可复用部分**：
- `beforeLoad` 路由守卫 → 对应我们的 `AuthGuard`
- 登录/注册后自动跳转逻辑
- 已登录用户访问 `/login` 时重定向到首页

**注意**：本项目用 SQLite raw SQL，不需要它的 SQLModel/PostgreSQL 部分。

---

### 11.4 `calchiwo/auth-system-from-scratch` — 从零构建认证系统

- **仓库**：https://github.com/calchiwo/auth-system-from-scratch
- **亮点**：2026 年 1 月更新，Argon2id 密码哈希、SQLite、Session 管理
- **最佳参考**：`backend/internal/security.py` 中的密码哈希实现，`backend/internal/repository/user.py` 中的 SQLite CRUD

**可直接复用的代码模式**：

```python
# Argon2id 密码哈希（比 bcrypt 更现代）
from argon2 import PasswordHasher
ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

def hash_password(password: str) -> str:
    return ph.hash(password)

def verify_password(password: str, hash: str) -> bool:
    try:
        return ph.verify(hash, password)
    except Exception:
        return False
```

**本项目建议**：考虑使用 Argon2id 替代 bcrypt（安全性更高，Python 标准库支持更好）。但如果团队更熟悉 bcrypt，保持 bcrypt 也完全可行。

---

### 11.5 `minsh30/Auth-RBAC-API` — 轻量 RBAC + SQLite

- **仓库**：https://github.com/minsh30/Auth-RBAC-API
- **亮点**：FastAPI + SQLAlchemy 2.0 async + SQLite + JWT + RBAC
- **最接近本项目架构**：使用 SQLite，admin/user 双角色，bcrypt 密码哈希

**可复用部分**：
- `app/models/user.py` — User 模型定义（id, username, email, hashed_password, role, is_active, created_at）
- `app/routes/auth.py` — `/register` `/login` `/me` 端点实现
- `app/dependencies.py` — `get_current_user` + `get_current_admin` 依赖注入模式

**本项目建议**：这是与本项目架构最接近的参考仓库。User 模型字段和 API 端点设计可以直接对应。

---

### 11.6 `ant-design/pro-components` — 登录/注册表单组件

- **仓库**：https://github.com/ant-design/pro-components
- **文档**：https://pro-components.antdigital.dev/components/login-form
- **关键组件**：`LoginForm` / `LoginFormPage`

**LoginForm 核心 API**：

| 参数 | 类型 | 说明 |
|------|------|------|
| `logo` | ReactNode | Logo 图 |
| `title` | ReactNode | 标题文字 |
| `subTitle` | ReactNode | 副标题 |
| `actions` | ReactNode | 表单底部操作区（如"注册账户"链接） |
| `message` | ReactNode | 表单顶部提示 |
| `onFinish` | (values) => Promise | 提交回调 |

**对本项目的适用性**：本项目没有安装 antd，但可以借鉴其 LoginForm 的布局结构和 API 设计来手写登录/注册表单。核心设计要点：

```
┌──────────────────────────────┐
│        [Logo]                │
│       标题                   │
│       副标题                 │
│                              │
│   ┌──────────────────────┐   │
│   │  用户名              │   │
│   ├──────────────────────┤   │
│   │  密码                │   │
│   ├──────────────────────┤   │
│   │  [登录]              │   │
│   └──────────────────────┘   │
│                              │
│   没有账户？立即注册 →       │
└──────────────────────────────┘
```

---

### 11.7 `lobehub/lobe-chat` — Auth Store 架构（Provider 无关模式）

- **仓库**：https://github.com/lobehub/lobe-chat
- **关键文件**：`src/store/user/slices/auth/action.ts`
- **架构亮点**：分形架构（Fractal Architecture）解耦鉴权 Provider

**核心模式 — StoreUpdater 注入**：

```
AuthProvider (抽象层)
├── Clerk Provider → UserUpdater.tsx  (将 Clerk 的 useUser/useSession → Zustand store)
├── NextAuth Provider → UserUpdater.tsx
└── BetterAuth Provider → UserUpdater.tsx

应用消费层 (与 Provider 无关)
└── const avatar = useUserStore(userProfileSelectors.userAvatar);
    const login = useUserStore(s => s.login);
```

**LobeUser 数据结构**（可直接参考）：

```typescript
interface LobeUser {
  avatar?: string;
  firstName?: string | null;
  fullName?: string | null;
  id: string;
  latestName?: string | null;
  username?: string | null;
}
```

**Auth Slice 接口**（可直接参考）：

```typescript
interface UserAuthAction {
  login: () => Promise<void>;
  logout: () => Promise<void>;
  refreshUserConfig: () => Promise<void>;
}
```

**对本项目的适用性**：
- 本项目使用 `useSyncExternalStore`（非 Zustand），但 StoreUpdater 的解耦思想完全适用
- `LobeUser` 数据结构可以直接映射为我们的 User 类型
- Auth Slice 的 login/logout/refresh 接口设计直接可用

---

### 11.8 决策建议：针对本项目的技术选型

| 层面 | 推荐方案 | 参考来源 |
|------|---------|---------|
| 密码哈希 | bcrypt (cost=12)，可选 Argon2id | `full-stack-fastapi-template` / `auth-system-from-scratch` |
| JWT 签发 | `create_access_token(user_id, username, role)` 动态字段 | `minsh30/Auth-RBAC-API` |
| 依赖注入 | `get_current_user()` → `get_current_admin(user)` 两级 | `fastapi-users` + `minsh30/Auth-RBAC-API` |
| User Store | raw SQL `_ensure_schema()` 模式（与现有 knowledge_store 一致） | 项目自身模式 + `calchiwo/auth-system-from-scratch` 的 SQLite CRUD |
| API 路由组织 | 按资源分组：`auth.py`（登录/注册/me）+ `users.py`（个人资料）+ `admin_users.py`（管理） | `fastapi-users` Router 模式 |
| 前端 Auth Store | 扩展现有 `useSyncExternalStore` 的 `authStore.ts` | LobeChat Auth Slice 接口设计 |
| 登录/注册 UI | 手写（本项目无 antd），参考 ProComponents LoginForm 布局 | `ant-design/pro-components` |
| 路由守卫 | `AuthGuard` 分级：`requireAuth` / `requireAdmin` | `full-stack-fastapi-template` beforeLoad |
| 安全加固 | 恒定时间比对 + 假 hash 防枚举 + 登录限流 | `full-stack-fastapi-template` 三项核心实践 |

### 11.9 代码复用优先级

```
P0（必须直接参考/复用）:
  - full-stack-fastapi-template: 密码哈希、时序攻击防护、假 hash 防枚举
  - minsh30/Auth-RBAC-API: User 模型字段、API 端点结构、RBAC 依赖注入
  - lobehub/lobe-chat: Auth Store 接口设计、User 数据结构

P1（按需参考）:
  - fastapi-users: Router 组织方式、JWT Strategy 配置
  - ant-design/pro-components: LoginForm 布局、表单验证 UX

P2（可选参考）:
  - calchiwo/auth-system-from-scratch: Argon2id 实现（如果决定用 Argon2id）
  - justb4/fastapi-users-starter: Alembic 迁移脚本（如果后续引入）
```

---

## 12. 更新后的实现阶段（融合参考仓库）

以下 Phase 已针对上述调研结果进行调整（**加粗** = 具体参考来源）：

### Phase 1 — 后端用户基础设施

- [ ] 添加 `bcrypt` 依赖到 `pyproject.toml` → **参考 `full-stack-fastapi-template` 的 pwdlib + Argon2/bcrypt 模式**
- [ ] 新增 `backend/app/persistence/user_store.py` → **参考 `calchiwo/auth-system-from-scratch` 的 SQLite CRUD，复用项目自身 `knowledge_store.py` 的 `_ensure_schema()` 模式**
- [ ] 新增 `backend/app/models/schemas.py` 用户 Schema → **参考 `minsh30/Auth-RBAC-API` 的 User 模型字段**
- [ ] 修改 `backend/app/auth/jwt.py` → **参考 `minsh30/Auth-RBAC-API` 的 `create_access_token(user_id, username, role)` 动态字段**
- [ ] 新增 `backend/app/auth/password.py` → **参考 `full-stack-fastapi-template` 的 `secrets.compare_digest` + 假 hash 防枚举**
- [ ] 单元测试 `tests/test_user_store.py`

### Phase 2 — 后端 API 端点

- [ ] 新增 `backend/app/api/endpoints/users.py` → **参考 `fastapi-users` 的 Router 组织模式**
- [ ] 修改 `backend/app/api/endpoints/auth.py` → **参考 `minsh30/Auth-RBAC-API` 的 register/login/me 端点**
- [ ] 修改 `backend/app/api/dependencies.py` → **参考 `fastapi-users` 的 `get_user_manager` 注入模式 + `minsh30/Auth-RBAC-API` 的两级依赖**
- [ ] 社区端点 user_id 绑定 JWT → **参考 `full-stack-fastapi-template` 的 `current_user` 依赖注入**

### Phase 3 — 前端用户系统

- [ ] 改造 `authStore.ts` → **参考 LobeChat 的 `LobeUser` 数据结构 + Auth Slice 接口**
- [ ] 新增注册页 → **参考 `ant-design/pro-components` LoginForm 布局结构**
- [ ] 改造登录页 → **同上，增加注册链接 + 角色自适应**
- [ ] 新增 `UserMenu.tsx` → **参考 LobeChat 的 StoreUpdater 解耦模式**

### Phase 4 — 管理员用户管理

- [ ] 管理后台新增用户管理 Tab → **参考 `minsh30/Auth-RBAC-API` 的 admin 端点设计**

### Phase 5 — 加固

- [ ] JWT 刷新令牌 + 登录限流 → **参考 `full-stack-fastapi-template` 的 token 管理 + 限流中间件**
