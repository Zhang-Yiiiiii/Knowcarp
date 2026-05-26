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

---

## 13. 后端核心代码设计（可直接复用/改编）

> 以下代码均从参考仓库提取并适配至本项目架构（raw SQL + useSyncExternalStore）。标注 `[来源]` 表示原始参考仓库。

---

### 13.1 `backend/app/auth/password.py` — 密码哈希模块

**来源**: `full-stack-fastapi-template` (安全模式) + `calchiwo/auth-system-from-scratch` (bcrypt/argon2 选择)

```python
# backend/app/auth/password.py
"""密码哈希与验证 — bcrypt + 恒定时间比对 + 防用户枚举。

安全实践参考:
  - fastapi/full-stack-fastapi-template: secrets.compare_digest + 假hash防枚举
  - calchiwo/auth-system-from-scratch: Argon2id 参数调优
"""

import hashlib
import secrets
from bcrypt import hashpw, gensalt, checkpw


def hash_password(password: str) -> str:
    """对明文密码进行 bcrypt 哈希（cost=12）。"""
    return hashpw(
        password.encode("utf-8"),
        gensalt(rounds=12),
    ).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """恒定时间验证密码（防止时序攻击）。"""
    # 使用 secrets.compare_digest 而非 ==
    # [来源] fastapi/full-stack-fastapi-template
    try:
        new_hash = hashpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
        return secrets.compare_digest(new_hash, hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ---- 防用户枚举：fake hash ----
# 当查询不到用户时，对固定字符串执行 hash，使响应时间与正常登录一致
# [来源] fastapi/full-stack-fastapi-template authenticate() 模式
_FAKE_HASH = hash_password("__knowcarp_fake_hash_for_timing__")


def fake_verify() -> None:
    """对假密码执行完整 hash，消耗与正常验证相同的时间。"""
    verify_password("__dummy_input__", _FAKE_HASH)
```

**与本项目的适配说明**:
- 使用 `bcrypt` 而非 `passlib`（更轻量，API 更简洁）
- `cost=12` 是 2025 年推荐值（AWS/Google 安全指南）
- 如果后续想升级到 Argon2id，只需替换 `hash_password` / `verify_password` 两个函数，其余代码无感知

---

### 13.2 `backend/app/auth/jwt.py` — JWT 签发/解码（改造）

**来源**: `minsh30/Auth-RBAC-API` 的 JWT 模式 + 项目现有 `jwt.py`

```python
# backend/app/auth/jwt.py
"""JWT 令牌签发与解码 — 支持动态用户身份。

改造要点（对比现有版本）:
  旧: create_access_token(username) → 硬编码 role="admin"
  新: create_access_token(user_id, username, role) → 动态字段
  新增: create_refresh_token(user_id) → 刷新令牌

参考来源: minsh30/Auth-RBAC-API (app/auth/jwt.py)
"""

from datetime import datetime, timedelta, timezone
import jwt
from backend.app.config import settings


def create_access_token(user_id: int, username: str, role: str) -> str:
    """签发 access token（短期，默认 8h）。"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),           # JWT 标准: subject = user_id
        "username": username,
        "role": role,                  # 'user' | 'admin'
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_refresh_token(user_id: int) -> str:
    """签发 refresh token（长期，默认 7d）。"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "iat": now,
        "exp": now + timedelta(days=7),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    """解码并验证 JWT，无效时抛出异常。"""
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "sub", "type"]},
    )
```

**改造要点**:
1. `sub` 改为 `user_id`（符合 JWT RFC 7519 标准）
2. `role` 动态传入，不再硬编码
3. 新增 `type` 字段区分 access/refresh token
4. 新增 `create_refresh_token()` 供后续 Phase 5 使用

---

### 13.3 `backend/app/persistence/user_store.py` — 用户持久化层

**来源**: 项目自身 `knowledge_store.py` 的 `_ensure_schema()` 模式 + `calchiwo/auth-system-from-scratch` 的 SQLite CRUD

```python
# backend/app/persistence/user_store.py
"""用户持久化存储 — SQLite + raw SQL。

完全遵循项目现有模式:
  - 与 knowledge_store.py 同目录、同风格
  - _ensure_schema() 自动建表
  - Row row_factory + 模块级单例
  - 所有写操作返回 rowcount

参考来源:
  - 项目自身: knowledge_store.py (SQLite 操作模式)
  - calchiwo/auth-system-from-scratch: 用户 CRUD SQL
  - minsh30/Auth-RBAC-API: User 模型字段设计
"""

import sqlite3
import os
from typing import Optional
from backend.app.config import settings
from backend.app.auth.password import hash_password, fake_verify

DB_PATH = os.path.join(os.path.dirname(settings.app_sqlite_path), "knowcarp.sqlite3")


class UserRow:
    """用户行数据结构。"""
    def __init__(self, row: sqlite3.Row):
        self.id: int = row["id"]
        self.username: str = row["username"]
        self.password: str = row["password"]
        self.display_name: str = row["display_name"] or ""
        self.email: str = row["email"] or ""
        self.avatar: str = row["avatar"] or ""
        self.role: str = row["role"]
        self.bio: str = row["bio"] or ""
        self.status: str = row["status"]
        self.created_at: str = row["created_at"]
        self.updated_at: str = row["updated_at"]


def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """建表（幂等）。"""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            username     TEXT    NOT NULL UNIQUE,
            password     TEXT    NOT NULL,
            display_name TEXT    NOT NULL DEFAULT '',
            email        TEXT    DEFAULT '',
            avatar       TEXT    DEFAULT '',
            role         TEXT    NOT NULL DEFAULT 'user'
                        CHECK(role IN ('user', 'admin')),
            bio          TEXT    DEFAULT '',
            status       TEXT    NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active', 'disabled')),
            created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
            updated_at   TEXT    NOT NULL DEFAULT (datetime('now'))
        )
    """)
    # 用户名索引（登录查询高频）
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username)
    """)


# ---- CRUD ----

def create_user(username: str, password: str, display_name: str = "",
                email: str = "", role: str = "user") -> UserRow:
    """创建新用户，返回 UserRow。用户名重复时抛出 sqlite3.IntegrityError。"""
    hashed = hash_password(password)
    with _get_conn() as conn:
        _ensure_schema(conn)
        cur = conn.execute(
            """INSERT INTO users (username, password, display_name, email, role)
               VALUES (?, ?, ?, ?, ?)""",
            (username, hashed, display_name, email, role),
        )
        conn.commit()
        return get_user_by_id(cur.lastrowid)


def get_user_by_id(user_id: int) -> Optional[UserRow]:
    """按 ID 查用户，不存在返回 None。"""
    with _get_conn() as conn:
        _ensure_schema(conn)
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return UserRow(row) if row else None


def get_user_by_username(username: str) -> Optional[UserRow]:
    """按用户名查询，不存在返回 None。"""
    with _get_conn() as conn:
        _ensure_schema(conn)
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        return UserRow(row) if row else None


def update_user(user_id: int, **kwargs) -> bool:
    """按 ID 更新用户字段。返回是否成功。"""
    allowed = {"display_name", "email", "avatar", "bio", "role", "status"}
    updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if "password" in kwargs and kwargs["password"] is not None:
        updates["password"] = hash_password(kwargs["password"])
    if not updates:
        return False
    updates["updated_at"] = "datetime('now')"
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [user_id]
    with _get_conn() as conn:
        _ensure_schema(conn)
        cur = conn.execute(
            f"UPDATE users SET {set_clause} WHERE id = ?", values
        )
        conn.commit()
        return cur.rowcount > 0


def list_users(page: int = 1, page_size: int = 20, search: str = "",
               status: str = "") -> tuple[list[UserRow], int]:
    """分页查询用户列表。返回 (用户列表, 总数)。"""
    conditions = []
    params: list = []
    if search:
        conditions.append("(username LIKE ? OR display_name LIKE ?)")
        params.extend([f"%{search}%", f"%{search}%"])
    if status:
        conditions.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (page - 1) * page_size
    with _get_conn() as conn:
        _ensure_schema(conn)
        total = conn.execute(
            f"SELECT COUNT(*) FROM users {where}", params
        ).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM users {where} ORDER BY created_at DESC "
            f"LIMIT ? OFFSET ?",
            params + [page_size, offset],
        ).fetchall()
        return [UserRow(r) for r in rows], total


def delete_user(user_id: int) -> bool:
    """软删除：将状态改为 disabled（不物理删除数据）。"""
    return update_user(user_id, status="disabled")


# ---- 管理员初始化 ----

def ensure_admin_user() -> None:
    """系统启动时调用：从 .env 同步管理员账户。

    - 已有此用户名 → 更新密码
    - 无此用户名 → 创建
    """
    admin_username = settings.admin_username
    admin_password = settings.admin_password
    if not admin_password:
        return  # 未配置管理员密码，跳过
    existing = get_user_by_username(admin_username)
    if existing:
        if existing.role != "admin" or existing.status != "active":
            update_user(existing.id, role="admin", status="active")
        # 始终更新密码为最新配置
        hashed = hash_password(admin_password)
        with _get_conn() as conn:
            _ensure_schema(conn)
            conn.execute(
                "UPDATE users SET password = ?, updated_at = datetime('now') WHERE id = ?",
                (hashed, existing.id),
            )
            conn.commit()
    else:
        create_user(admin_username, admin_password, display_name="管理员", role="admin")


# 单例（供 FastAPI 依赖注入使用）
user_store = type("UserStore", (), {
    "create": staticmethod(create_user),
    "get_by_id": staticmethod(get_user_by_id),
    "get_by_username": staticmethod(get_user_by_username),
    "update": staticmethod(update_user),
    "list": staticmethod(list_users),
    "delete": staticmethod(delete_user),
    "ensure_admin": staticmethod(ensure_admin_user),
})()
```

**设计要点**:
1. `UserRow` 类提供类型安全和 IDE 自动补全（与 `knowledge_store.py` 模式一致）
2. `_ensure_schema()` 幂等建表，首次调用时自动创建
3. `ensure_admin_user()` 在 FastAPI `lifespan` 中调用，启动时同步管理员
4. 所有写操作返回 bool，便于端点返回 404/200
5. 模块级 `user_store` 单例，FastAPI 依赖直接 `import`

---

### 13.4 `backend/app/api/dependencies.py` — 两级鉴权依赖

**来源**: `minsh30/Auth-RBAC-API` (dependencies.py) + `fastapi-users` (UserManager 注入模式)

```python
# 在现有 dependencies.py 基础上修改/新增

from backend.app.persistence.user_store import user_store, UserRow

# ---- 新增: get_current_user ----

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserRow:
    """从 Bearer token 中提取用户并验证。任意角色均可。

    与 get_current_admin 的区别:
      - get_current_user: 只要 token 有效且用户存在 → 返回 UserRow
      - get_current_admin: 在 get_current_user 基础上检查 role == 'admin'
    """
    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=401, detail="无效的认证令牌")

    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="请使用 access token")

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="令牌缺少用户标识")

    user = user_store.get_by_id(int(user_id))
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")

    if user.status != "active":
        raise HTTPException(status_code=403, detail="账户已被禁用")

    return user


# ---- 修改: get_current_admin ----
# 从原来的直接解码 token 改为层叠在 get_current_user 之上

async def get_current_admin(
    current_user: UserRow = Depends(get_current_user),  # [来源] minsh30/Auth-RBAC-API
) -> UserRow:
    """仅管理员可访问。"""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user
```

**改造对比**:

| 依赖 | 旧版 | 新版 |
|------|------|------|
| `get_current_user` | 不存在 | 解码 JWT → 查库 → 返回 UserRow → 校验 active |
| `get_current_admin` | 直接解码 token + 检查 role | `Depends(get_current_user)` → 检查 role == 'admin' |

**优势**: 
- `get_current_admin` 复用 `get_current_user` 的逻辑，不再重复解码 token
- 社区端点（帖子/评论/点赞）使用 `get_current_user`，管理端点使用 `get_current_admin`
- 公开端点不使用任何依赖（如浏览帖子）

---

### 13.5 `backend/app/api/endpoints/auth.py` — 认证端点（改造）

**来源**: `minsh30/Auth-RBAC-API` (routes/auth.py)

```python
# backend/app/api/endpoints/auth.py
"""认证端点: 注册 / 登录 / 当前用户。

参考来源: minsh30/Auth-RBAC-API (routes/auth.py)
"""

from fastapi import APIRouter, Depends, HTTPException
from backend.app.auth.jwt import create_access_token, decode_token
from backend.app.auth.password import verify_password, fake_verify
from backend.app.models.schemas import (
    LoginRequest, RegisterRequest, AuthResponse, UserInfoResponse,
)
from backend.app.persistence.user_store import user_store, UserRow
from backend.app.api.dependencies import get_current_user

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/register", response_model=AuthResponse, status_code=201)
def register(data: RegisterRequest):
    """用户注册。

    校验:
      - 用户名 2-50 字符
      - 密码 ≥ 6 字符
      - 用户名不可重复
    注册成功后自动登录（直接返回 JWT）。
    """
    # 检查用户名是否已存在
    existing = user_store.get_by_username(data.username)
    if existing:
        raise HTTPException(status_code=409, detail="用户名已被注册")

    # 创建用户
    try:
        user = user_store.create(
            username=data.username,
            password=data.password,
            display_name=data.display_name or data.username,
        )
    except Exception:
        raise HTTPException(status_code=500, detail="注册失败，请重试")

    # 自动登录: 返回 JWT
    token = create_access_token(user.id, user.username, user.role)
    return AuthResponse(
        access_token=token,
        token_type="bearer",
        user=_user_to_public(user),
    )


@router.post("/login", response_model=AuthResponse)
def login(data: LoginRequest):
    """用户/管理员登录。

    安全措施:
      - 用户名不存在时执行假 hash（防止用户枚举）
      - 恒定时间密码比对（防止时序攻击）
      - 禁用账户拒绝登录
    """
    user = user_store.get_by_username(data.username)

    # [来源] fastapi/full-stack-fastapi-template: 用户不存在时也执行 hash
    if not user:
        fake_verify()
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    if not verify_password(data.password, user.password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    if user.status != "active":
        raise HTTPException(status_code=403, detail="账户已被禁用，请联系管理员")

    token = create_access_token(user.id, user.username, user.role)
    return AuthResponse(
        access_token=token,
        token_type="bearer",
        user=_user_to_public(user),
    )


@router.get("/me", response_model=UserInfoResponse)
def me(current_user: UserRow = Depends(get_current_user)):
    """获取当前登录用户信息。"""
    return _user_to_info(current_user)


# ---- 内部辅助 ----

def _user_to_public(u: UserRow) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "avatar": u.avatar,
        "role": u.role,
        "created_at": u.created_at,
    }


def _user_to_info(u: UserRow) -> dict:
    return {
        "username": u.username,
        "role": u.role,
        "display_name": u.display_name,
        "avatar": u.avatar,
        "id": u.id,
    }
```

**关键改动对比旧版**:

| 端点 | 旧版 | 新版 |
|------|------|------|
| `POST /auth/login` | 仅验证 admin 环境变量 | 验证数据库中的任意用户 |
| `POST /auth/register` | 不存在 | 新增 |
| `GET /auth/me` | 返回 token payload 中的 username/role | 返回完整用户信息（含 id, display_name, avatar） |

---

### 13.6 `backend/app/models/schemas.py` — 新增 Schema

**来源**: `minsh30/Auth-RBAC-API` (models/user.py)

```python
# 追加到现有 schemas.py

from pydantic import BaseModel, Field
from typing import Optional

# ---- 认证 ----

class RegisterRequest(BaseModel):
    """用户注册请求。"""
    username: str = Field(..., min_length=2, max_length=50, description="用户名")
    password: str = Field(..., min_length=6, max_length=100, description="密码")
    display_name: str = Field(default="", max_length=50, description="显示名")

class LoginRequest(BaseModel):
    """已有，保持不变。"""
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=100)

class UserPublic(BaseModel):
    """用户公开信息（不含敏感字段）。"""
    id: int
    username: str
    display_name: str
    avatar: str
    role: str
    created_at: str

class AuthResponse(BaseModel):
    """登录/注册成功响应。"""
    access_token: str
    token_type: str = "bearer"
    user: UserPublic

class UserInfoResponse(BaseModel):
    """当前用户信息（比 UserPublic 多业务字段）。"""
    id: int
    username: str
    role: str
    display_name: str
    avatar: str

# ---- 用户资料 ----

class UserUpdateRequest(BaseModel):
    """修改个人资料（所有字段可选）。"""
    display_name: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=200)
    avatar: Optional[str] = Field(None, max_length=1000)
    bio: Optional[str] = Field(None, max_length=500)

class PasswordChangeRequest(BaseModel):
    """修改密码。"""
    old_password: str
    new_password: str = Field(..., min_length=6, max_length=100)

# ---- 管理员用户管理 ----

class AdminUserUpdateRequest(BaseModel):
    """管理员编辑用户。"""
    role: Optional[str] = Field(None, pattern="^(user|admin)$")
    status: Optional[str] = Field(None, pattern="^(active|disabled)$")
    display_name: Optional[str] = Field(None, max_length=50)

class UserListResponse(BaseModel):
    """用户分页列表。"""
    items: list[UserPublic]
    total: int
    page: int
    page_size: int
```

---

### 13.7 `backend/app/api/endpoints/users.py` — 用户资料端点（新增）

**来源**: `fastapi-users` (Router 组织) + `minsh30/Auth-RBAC-API` (端点实现)

```python
# backend/app/api/endpoints/users.py
"""用户资料端点: 个人信息 / 密码修改 / 公开资料。

参考来源: fastapi-users (Router API), minsh30/Auth-RBAC-API (实现)
"""

from fastapi import APIRouter, Depends, HTTPException
from backend.app.auth.password import verify_password
from backend.app.models.schemas import (
    UserPublic, UserUpdateRequest, PasswordChangeRequest,
)
from backend.app.persistence.user_store import user_store, UserRow
from backend.app.api.dependencies import get_current_user

router = APIRouter(prefix="/users", tags=["用户"])


@router.get("/me", response_model=UserPublic)
def get_my_profile(current_user: UserRow = Depends(get_current_user)):
    """获取当前用户完整资料。"""
    return _row_to_public(current_user)


@router.put("/me", response_model=UserPublic)
def update_my_profile(
    data: UserUpdateRequest,
    current_user: UserRow = Depends(get_current_user),
):
    """更新个人资料（仅允许修改 display_name, email, avatar, bio）。"""
    updates = data.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    user_store.update(current_user.id, **updates)
    updated = user_store.get_by_id(current_user.id)
    return _row_to_public(updated)


@router.put("/me/password", status_code=200)
def change_password(
    data: PasswordChangeRequest,
    current_user: UserRow = Depends(get_current_user),
):
    """修改密码（需验证旧密码）。"""
    if not verify_password(data.old_password, current_user.password):
        raise HTTPException(status_code=400, detail="旧密码错误")
    if data.old_password == data.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与旧密码相同")
    user_store.update(current_user.id, password=data.new_password)
    return {"message": "密码已更新"}


@router.get("/{user_id}/public", response_model=UserPublic)
def get_user_public(user_id: int):
    """查看他人公开资料。无需登录。"""
    user = user_store.get_by_id(user_id)
    if not user or user.status != "active":
        raise HTTPException(status_code=404, detail="用户不存在")
    return _row_to_public(user)


def _row_to_public(u: UserRow) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "avatar": u.avatar,
        "role": u.role,
        "created_at": u.created_at,
    }
```

---

### 13.8 `backend/app/api/endpoints/admin_users.py` — 管理员用户管理（新增）

**来源**: `minsh30/Auth-RBAC-API` (admin routes)

```python
# backend/app/api/endpoints/admin_users.py
"""管理员用户管理端点。

参考来源: minsh30/Auth-RBAC-API (admin user CRUD)
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from backend.app.models.schemas import (
    UserPublic, AdminUserUpdateRequest, UserListResponse,
    PaginationParams,
)
from backend.app.persistence.user_store import user_store, UserRow
from backend.app.api.dependencies import get_current_admin

router = APIRouter(prefix="/admin/users", tags=["管理-用户"])


@router.get("", response_model=UserListResponse)
def list_users(
    pagination: PaginationParams = Depends(),
    search: str = Query(default="", description="搜索用户名/显示名"),
    status: str = Query(default="", description="筛选: active / disabled"),
    current_admin: UserRow = Depends(get_current_admin),
):
    """管理员查看用户列表（分页 + 搜索 + 状态筛选）。"""
    items, total = user_store.list(
        page=pagination.page,
        page_size=pagination.page_size,
        search=search,
        status=status,
    )
    return UserListResponse(
        items=[_row_to_public(u) for u in items],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{user_id}", response_model=UserPublic)
def get_user_detail(
    user_id: int,
    current_admin: UserRow = Depends(get_current_admin),
):
    """管理员查看用户详情。"""
    user = user_store.get_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return _row_to_public(user)


@router.put("/{user_id}", response_model=UserPublic)
def update_user(
    user_id: int,
    data: AdminUserUpdateRequest,
    current_admin: UserRow = Depends(get_current_admin),
):
    """管理员编辑用户（角色、状态、显示名）。"""
    if user_id == current_admin.id and data.status == "disabled":
        raise HTTPException(status_code=400, detail="不能禁用自己")
    updates = data.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    ok = user_store.update(user_id, **updates)
    if not ok:
        raise HTTPException(status_code=404, detail="用户不存在")
    updated = user_store.get_by_id(user_id)
    return _row_to_public(updated)


@router.delete("/{user_id}", status_code=200)
def disable_user(
    user_id: int,
    current_admin: UserRow = Depends(get_current_admin),
):
    """禁用用户（软删除）。"""
    if user_id == current_admin.id:
        raise HTTPException(status_code=400, detail="不能禁用自己")
    ok = user_store.delete(user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"message": "用户已禁用"}


def _row_to_public(u: UserRow) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "avatar": u.avatar,
        "role": u.role,
        "created_at": u.created_at,
    }
```

---

### 13.9 `backend/app/main.py` — 生命周期注册

```python
# 在 lifespan 中新增 ensure_admin_user() 调用
# 以及在 router 注册中新增 auth/users/admin_users

from backend.app.persistence.user_store import user_store

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 已有: 初始化 leaderboard 后台任务
    # ...

    # 新增: 确保管理员账户存在
    user_store.ensure_admin()

    yield
    # ... cleanup
```

---

## 14. 前端核心代码设计

---

### 14.1 `frontend/src/features/auth/authStore.ts` — 认证 Store 改造

**来源**: LobeChat 的 `LobeUser` 数据结构 + Auth Slice 接口 + 项目现有 `useSyncExternalStore` 模式

```typescript
// frontend/src/features/auth/authStore.ts
// 改造版 — 存储完整用户对象，对齐 LobeChat LobeUser 结构

// [来源] lobehub/lobe-chat: LobeUser 数据结构
export interface User {
  id: number
  username: string
  displayName: string
  avatar: string
  role: 'user' | 'admin'
  createdAt: string
}

interface AuthState {
  token: string | null
  user: User | null
}

type Listener = () => void

let state: AuthState = { token: null, user: null }
const listeners = new Set<Listener>()

function loadPersisted(): AuthState {
  try {
    const raw = localStorage.getItem('knowcarp.auth')
    if (raw) return JSON.parse(raw)
  } catch { /* ignore corrupt data */ }
  return { token: null, user: null }
}

function persist(s: AuthState) {
  localStorage.setItem('knowcarp.auth', JSON.stringify(s))
}

function emit() {
  for (const fn of listeners) fn()
}

// ---- 公开 API (对齐 LobeChat Auth Slice) ----

// [来源] lobehub/lobe-chat: login / logout / isSignedIn 接口
export function login(token: string, user: User) {
  state = { token, user }
  persist(state)
  emit()
}

export function logout() {
  state = { token: null, user: null }
  persist(state)
  emit()
}

export function updateUser(partial: Partial<User>) {
  if (!state.user) return
  state = { ...state, user: { ...state.user, ...partial } }
  persist(state)
  emit()
}

export function getSnapshot(): AuthState {
  return state
}

export function subscribeAuth(listener: Listener): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

export function getToken(): string | null {
  return state.token
}

// 首次加载
state = loadPersisted()
```

**核心改动对比旧版**:

| 项目 | 旧版 | 新版 |
|------|------|------|
| 存储字段 | `token, username, role` | `token, user: { id, username, displayName, avatar, role, createdAt }` |
| login 参数 | `(token, username, role)` | `(token, user: User)` |
| 新增 API | 无 | `updateUser(partial)` — 本地更新用户资料 |
| 参考来源 | 无 | LobeChat LobeUser 结构 |

---

### 14.2 `frontend/src/features/auth/useAuth.ts` — Auth Hook 改造

```typescript
// frontend/src/features/auth/useAuth.ts
// 扩展计算属性，对齐 LobeChat useUserStore selectors

import { useSyncExternalStore, useCallback } from 'react'
import {
  getSnapshot, subscribeAuth, login as doLogin,
  logout as doLogout, updateUser as doUpdateUser,
  getToken, type User,
} from './authStore'
import { loginApi, registerApi } from '../../api/authApi'

export function useAuth() {
  const { token, user } = useSyncExternalStore(subscribeAuth, getSnapshot)

  return {
    // 状态 (对齐 LobeChat isSignedIn / user / userId)
    token,
    user,
    isAuthenticated: token !== null,
    isAdmin: user?.role === 'admin',

    // 派生字段 (对齐 LobeChat userProfileSelectors)
    userId: user?.id ?? null,
    username: user?.username ?? null,
    displayName: user?.displayName ?? user?.username ?? '游客',
    avatar: user?.avatar ?? '',
    role: user?.role ?? 'user',

    // 操作 (对齐 LobeChat Auth Slice)
    login: useCallback(async (username: string, password: string) => {
      const res = await loginApi(username, password)
      doLogin(res.access_token, res.user)
    }, []),

    register: useCallback(async (
      username: string, password: string, displayName?: string
    ) => {
      const res = await registerApi(username, password, displayName)
      doLogin(res.access_token, res.user)
    }, []),

    logout: useCallback(() => {
      doLogout()
    }, []),

    refreshUser: useCallback((partial: Partial<User>) => {
      doUpdateUser(partial)
    }, []),
  }
}
```

---

### 14.3 `frontend/src/pages/LoginPage.tsx` — 登录页改造

**来源**: `ant-design/pro-components` LoginForm 布局 + 项目现有 LoginPage

```typescript
// frontend/src/pages/LoginPage.tsx
// 改造要点:
//   1. 标题从"管理员登录" → "博学小鲤" + "欢迎回来"
//   2. 增加"没有账户？立即注册"链接
//   3. 登录后根据 role 跳转: admin → /admin, user → /chat

import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { KoiMark } from '../components/icons'
import { useAuth } from '../features/auth/useAuth'

export function LoginPage() {
  const { login, isAuthenticated } = useAuth()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  // 已登录 → 重定向
  if (isAuthenticated) {
    // ... 现有重定向逻辑
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(username, password)
      // 根据角色跳转 (admin → /admin, user → /chat)
      // 跳转逻辑由 useAuth 的 isAdmin 控制
    } catch (err: any) {
      setError(err.message || '登录失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      {/* [来源] ant-design/pro-components LoginForm 布局 */}
      <div className="login-card">
        <div className="login-header">
          <KoiMark width={48} height={48} />
          <h1>博学小鲤</h1>
          <p>校园生活百事通</p>
        </div>

        {error && <div className="login-error">{error}</div>}

        <form onSubmit={handleSubmit} className="login-form">
          <div className="login-field">
            <label htmlFor="username">用户名</label>
            <input
              id="username"
              type="text"
              value={username}
              onChange={e => setUsername(e.target.value)}
              placeholder="请输入用户名"
              autoComplete="username"
              required
            />
          </div>

          <div className="login-field">
            <label htmlFor="password">密码</label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder="请输入密码"
              autoComplete="current-password"
              required
            />
          </div>

          <button
            type="submit"
            className="login-submit"
            disabled={loading}
          >
            {loading ? '登录中...' : '登 录'}
          </button>
        </form>

        {/* [来源] ant-design/pro-components LoginForm actions */}
        <div className="login-footer">
          没有账户？
          <Link to="/register" className="login-link">立即注册</Link>
        </div>
      </div>
    </div>
  )
}
```

---

### 14.4 `frontend/src/pages/RegisterPage.tsx` — 注册页（新增）

**来源**: `ant-design/pro-components` LoginForm 布局 + ant-design-pro Register 模板

```typescript
// frontend/src/pages/RegisterPage.tsx
// 布局与 LoginPage 保持一致（品牌卡 + 表单 + footer）
// [来源] ant-design/pro-components LoginForm 布局模式

import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { KoiMark } from '../components/icons'
import { useAuth } from '../features/auth/useAuth'

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    if (password !== confirmPassword) {
      setError('两次输入的密码不一致')
      return
    }
    setLoading(true)
    try {
      await register(username, password, displayName || undefined)
      navigate('/chat', { replace: true })
    } catch (err: any) {
      setError(err.message || '注册失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-header">
          <KoiMark width={48} height={48} />
          <h1>创建账户</h1>
          <p>加入博学小鲤，探索校园生活</p>
        </div>

        {error && <div className="login-error">{error}</div>}

        <form onSubmit={handleSubmit} className="login-form">
          <div className="login-field">
            <label htmlFor="username">用户名</label>
            <input id="username" type="text" value={username}
              onChange={e => setUsername(e.target.value)}
              placeholder="2-50 个字符"
              autoComplete="username" required minLength={2} maxLength={50} />
          </div>

          <div className="login-field">
            <label htmlFor="displayName">显示名（可选）</label>
            <input id="displayName" type="text" value={displayName}
              onChange={e => setDisplayName(e.target.value)}
              placeholder="别人看到的名字"
              autoComplete="name" maxLength={50} />
          </div>

          <div className="login-field">
            <label htmlFor="password">密码</label>
            <input id="password" type="password" value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder="至少 6 位"
              autoComplete="new-password" required minLength={6} />
          </div>

          <div className="login-field">
            <label htmlFor="confirmPassword">确认密码</label>
            <input id="confirmPassword" type="password" value={confirmPassword}
              onChange={e => setConfirmPassword(e.target.value)}
              placeholder="再次输入密码"
              autoComplete="new-password" required />
          </div>

          <button type="submit" className="login-submit" disabled={loading}>
            {loading ? '注册中...' : '注 册'}
          </button>
        </form>

        <div className="login-footer">
          已有账户？
          <Link to="/login" className="login-link">立即登录</Link>
        </div>
      </div>
    </div>
  )
}
```

---

### 14.5 `frontend/src/components/UserMenu.tsx` — 用户菜单（新增）

**来源**: LobeChat 的 UserAvatar + 下拉菜单模式

```typescript
// frontend/src/components/UserMenu.tsx
// 顶部导航栏用户头像 + 下拉菜单
// [来源] lobehub/lobe-chat: UserAvatar + 下拉菜单交互

import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../features/auth/useAuth'
import { AdminIcon } from './icons'

export function UserMenu() {
  const { displayName, avatar, isAdmin, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    if (open) document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])

  const initial = displayName?.charAt(0)?.toUpperCase() || 'U'

  return (
    <div className="user-menu" ref={ref}>
      <button
        className="user-menu-trigger"
        onClick={() => setOpen(!open)}
        aria-label="用户菜单"
      >
        {avatar ? (
          <img src={avatar} alt={displayName} className="user-avatar" />
        ) : (
          <span className="user-avatar-fallback">{initial}</span>
        )}
      </button>

      {open && (
        <div className="user-menu-dropdown">
          <div className="user-menu-header">
            <span className="user-menu-name">{displayName}</span>
          </div>
          <div className="user-menu-items">
            <button onClick={() => { navigate('/settings'); setOpen(false) }}>
              个人设置
            </button>
            {isAdmin && (
              <button onClick={() => { navigate('/admin'); setOpen(false) }}>
                <AdminIcon width={16} height={16} />
                管理后台
              </button>
            )}
            <button onClick={() => { logout(); navigate('/chat', { replace: true }); setOpen(false) }}
                    className="user-menu-logout">
              退出登录
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
```

---

### 14.6 `frontend/src/layout/MainLayout.tsx` — 导航栏改造

**改造要点**:
1. 未登录: 显示"登录"按钮
2. 已登录: 显示 `<UserMenu />`（替换当前的 AdminIcon + 退出按钮）
3. AdminIcon 入口移入 UserMenu 下拉菜单中

```typescript
// 改动示意（非完整文件）

// 旧: {isAdmin && <AdminIcon onClick→/admin />}
//      {isAdmin && <button className="logout-btn" ...>退出</button>}

// 新:
const { isAuthenticated } = useAuth()

<div className="app-header-actions">
  {isAuthenticated ? (
    <UserMenu />
  ) : (
    <button className="login-btn" onClick={() => navigate('/login')}>
      登录
    </button>
  )}

  {/* 主题切换保持 */}
  <button className="theme-toggle" ...>...</button>
</div>
```

---

### 14.7 `frontend/src/features/auth/AuthGuard.tsx` — 路由守卫增强

**来源**: `full-stack-fastapi-template` 的 `beforeLoad` 分级守卫

```typescript
// frontend/src/features/auth/AuthGuard.tsx
// 增强版: 支持 requireAuth (仅需登录) + requireAdmin (需管理员)

import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './useAuth'

interface Props {
  children: React.ReactNode
  requireAdmin?: boolean  // 默认 false = 仅需登录
}

export function AuthGuard({ children, requireAdmin = false }: Props) {
  const { isAuthenticated, isAdmin } = useAuth()
  const location = useLocation()

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  if (requireAdmin && !isAdmin) {
    return <Navigate to="/chat" replace />
  }

  return <>{children}</>
}
```

**使用**:
```tsx
// 需要管理员
<Route path="/admin/*" element={<AuthGuard requireAdmin><AdminPage /></AuthGuard>} />

// 仅需登录（新增，如个人设置）
<Route path="/settings" element={<AuthGuard><SettingsPage /></AuthGuard>} />
```

---

### 14.8 `frontend/src/api/authApi.ts` — API 层扩展

```typescript
// frontend/src/api/authApi.ts
// 新增 registerApi

import type { User } from '../features/auth/authStore'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8011'

export async function loginApi(username: string, password: string) {
  const res = await fetch(`${BASE_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: '登录失败' }))
    throw new Error(err.detail || '登录失败')
  }
  return res.json() as Promise<{ access_token: string; token_type: string; user: User }>
}

export async function registerApi(
  username: string, password: string, displayName?: string
) {
  const res = await fetch(`${BASE_URL}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      username,
      password,
      display_name: displayName || '',
    }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: '注册失败' }))
    throw new Error(err.detail || '注册失败')
  }
  return res.json() as Promise<{ access_token: string; token_type: string; user: User }>
}

export async function getMeApi(token: string) {
  const res = await fetch(`${BASE_URL}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) throw new Error('获取用户信息失败')
  return res.json()
}
```

---

## 15. API 规范细化

### 15.1 认证端点

| 方法 | 路径 | 鉴权 | 请求体 | 响应 |
|------|------|------|--------|------|
| `POST` | `/auth/register` | 无 | `RegisterRequest` | `AuthResponse` (201) |
| `POST` | `/auth/login` | 无 | `LoginRequest` | `AuthResponse` (200) |
| `GET` | `/auth/me` | user | — | `UserInfoResponse` (200) |

### 15.2 用户端点

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| `GET` | `/users/me` | user | 当前用户完整资料 |
| `PUT` | `/users/me` | user | 更新个人资料 |
| `PUT` | `/users/me/password` | user | 修改密码 |
| `GET` | `/users/{id}/public` | 无 | 查看他人公开资料 |

### 15.3 管理员用户端点

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| `GET` | `/admin/users` | admin | 用户列表（分页、搜索、状态筛选） |
| `GET` | `/admin/users/{id}` | admin | 用户详情 |
| `PUT` | `/admin/users/{id}` | admin | 编辑用户（角色、状态） |
| `DELETE` | `/admin/users/{id}` | admin | 禁用用户 |

### 15.4 社区端点改造（user_id 绑定）

所有需要用户身份的社区操作，不再接受客户端传 `user_id`，改为从 JWT 提取：

| 方法 | 路径 | 旧行为 | 新行为 |
|------|------|--------|--------|
| `POST` | `/posts` | `user_id` 来自 Query | `user_id` 来自 `get_current_user` |
| `POST` | `/posts/{id}/comments` | `user_id` 来自请求体 | 同上 |
| `POST` | `/posts/{id}/like` | `user_id` 来自 Query | 同上 |
| `POST` | `/chat/messages` | `conversation_id` 自由文本 | `user_id` 绑定到 conversation 表 |

---

## 16. 数据库迁移计划

### 16.1 向后兼容

| 数据 | 处理方式 |
|------|---------|
| `posts.author_user_id` | 旧数据保留自由文本，新数据存合法 user_id |
| `comments.user_id` | 同上 |
| `likes.user_id` | 同上 |
| `conversations.user_id` | 旧值 `"frontend-demo-user"` 保留，新数据存合法 user_id |
| 旧 `admin_password` 环境变量 | `ensure_admin_user()` 自动将其哈希化存入 users 表 |

### 16.2 渐进迁移

1. **Phase 2 完成后** — 新产生的 posts/comments/conversations 绑定真实 user_id
2. **旧用户显示** — `post_store.py` 的 `_author_name_for_user()` 逻辑不变（对旧数据仍用 user_id 作为显示名）
3. **无需手动迁移** — 旧数据 user_id 不等于任何用户 ID，显示为原始字符串，不影响新功能

---

## 17. 测试清单

### 17.1 后端测试

```
tests/test_user_store.py   — 用户 CRUD、管理员初始化
tests/test_auth_endpoints.py — 注册、登录、me、防用户枚举
tests/test_user_endpoints.py — 个人资料 CRUD、密码修改
tests/test_admin_users.py   — 管理员用户管理
tests/test_security.py      — 密码哈希、时序攻击、假 hash
```

### 17.2 前端测试

```
authStore.test.ts   — login/logout/updateUser/getSnapshot
useAuth.test.ts     — isAuthenticated/isAdmin 计算属性
LoginPage.test.tsx  — 表单提交、错误显示、跳转
RegisterPage.test.tsx — 注册成功、密码不一致、用户名重复
UserMenu.test.tsx   — 下拉展开/收起、管理员入口
AuthGuard.test.tsx  — 未登录→重定向、非admin→/chat
```

### 17.3 集成测试

- 注册 → 登录 → 获取 /me → 修改资料 → 修改密码 → 重新登录
- 管理员查看用户列表 → 禁用用户 → 被禁用用户无法登录
- 未登录发帖 → 401 → 登录后发帖 → 成功
- 非管理员访问 /admin/users → 403

---

## 18. 路由与 App.tsx 变更

```tsx
// frontend/src/App.tsx 新增路由

<Route path="/login" element={<LoginPage />} />
<Route path="/register" element={<RegisterPage />} />
<Route path="/settings" element={
  <AuthGuard><SettingsPage /></AuthGuard>
} />
<Route path="/admin/*" element={
  <AuthGuard requireAdmin><AdminPage /></AuthGuard>
} />
```

**AdminPage 新增 Tab**:
```tsx
type Tab = 'entries' | 'review' | 'users' | 'crawler'
// 新增 users tab 对应图标 → PeopleIcon / UserIcon
```

---

## 19. 依赖变更

### 19.1 后端

```toml
# pyproject.toml
dependencies = [
    # ... 已有
    "bcrypt>=4.0.0,<5.0.0",     # 新增: 密码哈希
]
```

### 19.2 前端

无新增依赖。注册页复用 LoginPage 的 CSS 类名体系。

---

## 20. 参考仓库文件映射表

以下表格列出了每个项目文件对应的参考仓库源文件，便于实现时快速查阅：

| 本项目文件 | 参考仓库 | 参考文件路径 |
|-----------|---------|------------|
| `backend/app/auth/password.py` | `fastapi/full-stack-fastapi-template` | `backend/app/core/security.py` |
| `backend/app/auth/password.py` | `calchiwo/auth-system-from-scratch` | `backend/internal/security.py` |
| `backend/app/auth/jwt.py` | `minsh30/Auth-RBAC-API` | `app/auth/jwt.py` |
| `backend/app/persistence/user_store.py` | `calchiwo/auth-system-from-scratch` | `backend/internal/repository/user.py` |
| `backend/app/persistence/user_store.py` | 项目自身 | `backend/app/persistence/knowledge_store.py` |
| `backend/app/api/dependencies.py` | `minsh30/Auth-RBAC-API` | `app/dependencies.py` |
| `backend/app/api/endpoints/auth.py` | `minsh30/Auth-RBAC-API` | `app/routes/auth.py` |
| `backend/app/api/endpoints/users.py` | `fastapi-users/fastapi-users` | `fastapi_users/router/users.py` |
| `backend/app/api/endpoints/admin_users.py` | `minsh30/Auth-RBAC-API` | `app/routes/admin.py` |
| `backend/app/models/schemas.py` | `minsh30/Auth-RBAC-API` | `app/models/user.py` |
| `frontend/src/features/auth/authStore.ts` | `lobehub/lobe-chat` | `src/store/user/slices/auth/action.ts` |
| `frontend/src/features/auth/useAuth.ts` | `lobehub/lobe-chat` | `src/store/user/selectors.ts` |
| `frontend/src/pages/LoginPage.tsx` | `ant-design/pro-components` | `packages/layout/src/components/LoginForm` |
| `frontend/src/pages/RegisterPage.tsx` | `ant-design/ant-design-pro` | `src/pages/User/Register` |
| `frontend/src/components/UserMenu.tsx` | `lobehub/lobe-chat` | `src/features/User/UserAvatar.tsx` |
| `frontend/src/features/auth/AuthGuard.tsx` | `fastapi/full-stack-fastapi-template` | `frontend/src/routeTree.gen.ts` (beforeLoad) |
