# 管理员登录流程规范化 — 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 统一 `/auth/login` 和 `/admin/login` 认证链路，两路径均查 DB + bcrypt，补充 refresh_token，统一按 IP 限流。

**Architecture:** 后端删除 `app/auth/admin.py` 的明文比对，两个 login endpoint 共用 `user_store` + `verify_password` + `get_client_ip`。前端 `AuthResponse` 新增 `refresh_token`，`LoginPage.tsx` 删除 JWT 手动解码，`api/client.ts` 加 401 自动刷新。

**Tech Stack:** Python 3.11+ / FastAPI / PyJWT / bcrypt / React 19 / TypeScript / Vitest

---

## File Structure

| 文件 | 责任 |
|------|------|
| `backend/app/auth/admin.py` | **删除** — `verify_admin()` 不再需要 |
| `backend/app/auth/rate_limit.py` | **修改** — 新增 `get_client_ip()` 工具函数 |
| `backend/app/models/schemas.py` | **修改** — `AuthResponse` 加 `refresh_token` |
| `backend/app/api/endpoints/auth.py` | **修改** — 删 admin 拦截，加 refresh_token，用 `get_client_ip` |
| `backend/app/api/endpoints/admin.py` | **修改** — `admin_login` 查 DB + bcrypt，返回 `AuthResponse` |
| `backend/tests/test_auth_endpoints.py` | **修改** — 新增 admin 登录场景测试 |
| `frontend/src/api/authApi.ts` | **修改** — 类型加 `refresh_token` |
| `frontend/src/api/adminApi.ts` | **修改** — `adminLoginApi` 返回 `AuthResponse` |
| `frontend/src/api/client.ts` | **修改** — 加 401 自动 refresh 逻辑 |
| `frontend/src/features/auth/authStore.ts` | **修改** — `AuthState` 加 `refreshToken` |
| `frontend/src/features/auth/useAuth.ts` | **修改** — `login()` 传递 `refreshToken` |
| `frontend/src/pages/LoginPage.tsx` | **修改** — 删除 admin 路径 JWT 手动解码 |

---

### Task 1: 后端 — 删除 `app/auth/admin.py` 的 `verify_admin()` 函数

**Files:**
- Modify: `backend/app/auth/admin.py`

- [ ] **Step 1: 删除文件内容，保留空模块占位**

```python
"""Admin module — credential verification removed in favour of DB + bcrypt.

Admin login is now handled by endpoints/admin.py which queries the users
table via user_store + verify_password.
"""
```

- [ ] **Step 2: 验证后端导入仍然正常**

```bash
cd backend && python -c "from app.auth import admin; print('OK')"
```

Expected: `OK` — 模块仍可导入，无 import 错误。

- [ ] **Step 3: Commit**

```bash
git add backend/app/auth/admin.py
git commit -m "refactor(auth): remove verify_admin() plaintext comparison"
```

---

### Task 2: 后端 — `rate_limit.py` 新增 `get_client_ip()` 工具函数

**Files:**
- Modify: `backend/app/auth/rate_limit.py`

- [ ] **Step 1: 在文件末尾添加 `get_client_ip()` 函数**

编辑 `backend/app/auth/rate_limit.py`，在 `login_limiter = LoginRateLimiter()` 之后追加：

```python
def get_client_ip(request) -> str:
    """Extract client IP from the request, honouring X-Forwarded-For.

    Used by both /auth/login and /admin/login to derive a consistent
    client identity for rate limiting.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client is not None:
        return request.client.host
    return "unknown"
```

- [ ] **Step 2: 验证函数可导入**

```bash
cd backend && python -c "from app.auth.rate_limit import get_client_ip; print('OK')"
```

Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add backend/app/auth/rate_limit.py
git commit -m "feat(auth): add get_client_ip() shared utility to rate_limit module"
```

---

### Task 3: 后端 — `AuthResponse` schema 新增 `refresh_token`

**Files:**
- Modify: `backend/app/models/schemas.py` (approximately line 408)

- [ ] **Step 1: 修改 `AuthResponse` 类，添加 `refresh_token` 字段**

找到 `class AuthResponse(BaseModel):`（约 L408），替换为：

```python
class AuthResponse(BaseModel):
    """Returned on successful login or registration.

    Includes both access and refresh tokens so the client can rotate
    credentials without forcing a full re-login.
    """

    access_token: str
    token_type: str = "bearer"
    refresh_token: str
    user: UserPublic
```

- [ ] **Step 2: 验证 schema 导入**

```bash
cd backend && python -c "from app.models.schemas import AuthResponse; print(AuthResponse.model_fields.keys())"
```

Expected: 输出包含 `access_token`, `token_type`, `refresh_token`, `user`

- [ ] **Step 3: Commit**

```bash
git add backend/app/models/schemas.py
git commit -m "feat(schema): add refresh_token to AuthResponse"
```

---

### Task 4: 后端 — 重构 `/auth/login` endpoint

**Files:**
- Modify: `backend/app/api/endpoints/auth.py:66-125`

- [ ] **Step 1: 替换 `/auth/login` 函数体**

将 `auth.py` 中 `/auth/login` 函数（L66–125）替换为：

```python
@router.post("/auth/login", response_model=AuthResponse)
def login(request: LoginRequest, http_request: Request):
    """Login — works for both regular users and the pre-configured admin.

    All active users (user and admin) authenticate through this endpoint.
    Rate limiting is IP-based. Password comparison uses bcrypt with
    timing-safe verify + fake-hash anti-enumeration.
    """
    from app.auth.rate_limit import get_client_ip

    client_ip = get_client_ip(http_request)

    if login_limiter.is_blocked(client_ip):
        raise HTTPException(
            status_code=429,
            detail="登录尝试过于频繁，请 15 分钟后再试",
        )

    user = user_store.get_by_username(request.username)

    if user is not None:
        if not verify_password(request.password, user.password):
            remaining = login_limiter.record_failure(client_ip)
            raise HTTPException(
                status_code=401,
                detail=f"用户名或密码错误（剩余尝试次数：{remaining}）",
            )
        if user.status != "active":
            raise HTTPException(status_code=403, detail="账户已被禁用，请联系管理员")
        login_limiter.record_success(client_ip)
        access_token = create_access_token(user.id, user.username, user.role)
        refresh_token = create_refresh_token(user.id)
        return AuthResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            user=_user_to_public(user),
        )

    # No match — fake verify for timing defence
    fake_verify()
    remaining = login_limiter.record_failure(client_ip)
    raise HTTPException(
        status_code=401,
        detail=f"用户名或密码错误（剩余尝试次数：{remaining}）",
    )
```

**关键变化：**
- 删除了 `if user.role == "admin": fake_verify(); raise 401` 拦截块
- IP 提取改用 `get_client_ip(http_request)`
- 成功时签发 `refresh_token`
- 返回类型从 `LoginResponse` 改为 `AuthResponse`

- [ ] **Step 2: 同步更新 register endpoint 的返回值**

找到 `register()` 函数中 `create_access_token` 那行（约 L60），在它下面加一行 `refresh_token = create_refresh_token(user.id)`，并把 return 语句改为：

```python
access_token = create_access_token(user.id, user.username, user.role)
refresh_token = create_refresh_token(user.id)
return AuthResponse(
    access_token=access_token,
    refresh_token=refresh_token,
    user=_user_to_public(user),
)
```

- [ ] **Step 3: 运行现有 auth 测试，确认无回归**

```bash
cd backend && python -m pytest tests/test_auth_endpoints.py -v
```

Expected: 全部 PASS（admin 不再被拦截，现有测试仍然通过）

- [ ] **Step 4: Commit**

```bash
git add backend/app/api/endpoints/auth.py
git commit -m "refactor(auth): unify /auth/login — allow admin, add refresh_token, use get_client_ip"
```

---

### Task 5: 后端 — 重构 `/admin/login` endpoint

**Files:**
- Modify: `backend/app/api/endpoints/admin.py:50-73`

- [ ] **Step 1: 更新 imports**

读取 `admin.py` 顶部 import 区域。确认以下导入存在，不存在则添加：

```python
from app.auth.password import fake_verify, verify_password
from app.auth.jwt import create_access_token, create_refresh_token
from app.auth.rate_limit import get_client_ip, login_limiter
from app.models.schemas import AuthResponse, LoginRequest
from app.persistence.user_store import user_store
```

同时**删除** `from app.auth.admin import verify_admin` 这一行。

同时**删除** `from app.auth.jwt import create_access_token` 这行（如果有的话，需要在原来的 import 基础上调整）。

实际上检查现有的 `admin.py` L23–24：

```python
from app.auth.admin import verify_admin
from app.auth.jwt import create_access_token
```

需要把：
- `from app.auth.admin import verify_admin` → 删除
- `from app.auth.jwt import create_access_token` → `from app.auth.jwt import create_access_token, create_refresh_token`
- 添加 `from app.auth.password import fake_verify, verify_password`
- 添加 `from app.auth.rate_limit import get_client_ip, login_limiter`
- 添加 `from app.models.schemas import AuthResponse, UserPublic`
- 删除 L68 的惰性导入 `from app.persistence.user_store import user_store as us`，改为顶部 `from app.persistence.user_store import user_store`

- [ ] **Step 2: 替换 `admin_login()` 函数体**

将 L52–73 的 `admin_login()` 替换为：

```python
@router.post("/login", response_model=AuthResponse)
def admin_login(request: LoginRequest, http_request: Request):
    """Dedicated admin login — IP-rate-limited, DB + bcrypt, role-gated.

    Only users with role='admin' may pass. Credentials are verified
    against the users table — .env is only used at bootstrap time
    (ensure_admin).
    """
    client_ip = get_client_ip(http_request)

    if login_limiter.is_blocked(client_ip):
        raise HTTPException(status_code=429, detail="登录尝试过于频繁，请 15 分钟后再试")

    user = user_store.get_by_username(request.username)

    if user is None or not verify_password(request.password, user.password):
        if user is None:
            fake_verify()
        remaining = login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail=f"管理员凭据错误（剩余尝试次数：{remaining}）")

    if user.role != "admin":
        fake_verify()
        remaining = login_limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail=f"管理员凭据错误（剩余尝试次数：{remaining}）")

    if user.status != "active":
        raise HTTPException(status_code=403, detail="账户已被禁用，请联系管理员")

    login_limiter.record_success(client_ip)
    access_token = create_access_token(user.id, user.username, user.role)
    refresh_token = create_refresh_token(user.id)

    user_public = UserPublic(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar=user.avatar,
        role=user.role,
        created_at=user.created_at,
    )

    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=user_public,
    )
```

注意：`Request` 已经在文件顶部 `from fastapi import APIRouter, Depends, HTTPException` 中没有 `Request`，需要加上。

检查 `admin.py` 顶部：`from fastapi import APIRouter, Depends, HTTPException`

需要改成：`from fastapi import APIRouter, Depends, HTTPException, Request`

- [ ] **Step 3: 验证 admin 模块可导入且路由正确**

```bash
cd backend && python -c "from app.api.endpoints.admin import router; print([r.path for r in router.routes])"
```

Expected: 包含 `/login` 路径。

- [ ] **Step 4: Commit**

```bash
git add backend/app/api/endpoints/admin.py
git commit -m "refactor(admin): rewrite /admin/login — DB+bcrypt auth, get_client_ip, AuthResponse with refresh_token"
```

---

### Task 6: 后端 — 编写新增测试

**Files:**
- Modify: `backend/tests/test_auth_endpoints.py`

- [ ] **Step 1: 在文件末尾添加测试类**

```python
class TestAdminLoginFlow:
    """管理员登录两条路径的行为验证。"""

    def test_admin_can_login_via_auth_login(self, c: TestClient):
        """管理员应能通过 /auth/login 登录。"""
        u = _uname("admin_auth")
        # 通过 user_store 直接创建管理员用户（绕过注册的 role=user 默认值）
        from app.persistence.user_store import user_store
        user_store.create(u, "adminpass123", display_name="Admin User", role="admin")
        res = c.post("/auth/login", json={"username": u, "password": "adminpass123"})
        assert res.status_code == 200
        body = res.json()
        assert body["user"]["role"] == "admin"
        assert "refresh_token" in body

    def test_admin_login_rejects_regular_user(self, c: TestClient):
        """普通用户 POST /admin/login 应被拒绝。"""
        u = _uname("notadmin")
        c.post("/auth/register", json={"username": u, "password": "secret123"})
        res = c.post("/admin/login", json={"username": u, "password": "secret123"})
        assert res.status_code == 401
        assert "凭据错误" in res.json()["detail"]

    def test_admin_login_returns_full_response(self, c: TestClient):
        """管理员 POST /admin/login 应返回 user + refresh_token。"""
        u = _uname("admin_full")
        from app.persistence.user_store import user_store
        user_store.create(u, "adminpass123", display_name="Full Admin", role="admin")
        res = c.post("/admin/login", json={"username": u, "password": "adminpass123"})
        assert res.status_code == 200
        body = res.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert body["user"]["username"] == u
        assert body["user"]["role"] == "admin"
        assert body["user"]["display_name"] == "Full Admin"

    def test_login_returns_refresh_token(self, c: TestClient):
        """普通用户登录也应返回 refresh_token。"""
        u = _uname("rtok")
        c.post("/auth/register", json={"username": u, "password": "secret123"})
        res = c.post("/auth/login", json={"username": u, "password": "secret123"})
        assert res.status_code == 200
        body = res.json()
        assert "refresh_token" in body
        # verify it's a valid JWT with type=refresh
        from app.auth.jwt import decode_token
        payload = decode_token(body["refresh_token"])
        assert payload["type"] == "refresh"

    def test_admin_login_rate_limit_by_ip(self, c: TestClient):
        """/admin/login 应按 IP 限流（非 username）。"""
        from app.persistence.user_store import user_store
        user_store.create("admin_rl", "pw", role="admin")
        # 用同一 IP 连续错误登录应触发 429
        for _ in range(6):
            c.post("/admin/login", json={"username": "admin_rl", "password": "wrong"})
        res = c.post("/admin/login", json={"username": "admin_rl", "password": "pw"})
        assert res.status_code == 429

    def test_admin_login_uses_db_password_not_env(self, c: TestClient):
        """/admin/login 应使用 DB 密码，不依赖 .env。"""
        u = _uname("dbpw")
        from app.persistence.user_store import user_store
        user_store.create(u, "db_password", role="admin")
        # 即使 .env 密码不同，DB 密码也应生效
        res = c.post("/admin/login", json={"username": u, "password": "db_password"})
        assert res.status_code == 200
```

- [ ] **Step 2: 运行新测试**

```bash
cd backend && python -m pytest tests/test_auth_endpoints.py::TestAdminLoginFlow -v
```

Expected: 全部 PASS

- [ ] **Step 3: 运行全部 auth 测试确认无回归**

```bash
cd backend && python -m pytest tests/test_auth_endpoints.py -v
```

Expected: 全部 PASS

- [ ] **Step 4: Commit**

```bash
git add backend/tests/test_auth_endpoints.py
git commit -m "test: add admin login flow tests — dual-path, refresh_token, IP rate limit, DB password"
```

---

### Task 7: 前端 — 更新 `authApi.ts` 类型和 `authStore.ts`

**Files:**
- Modify: `frontend/src/api/authApi.ts`
- Modify: `frontend/src/features/auth/authStore.ts`

- [ ] **Step 1: `authApi.ts` — RawAuthResponse 和 AuthResponse 加 refresh_token**

在 `frontend/src/api/authApi.ts` 中：

```typescript
interface RawAuthResponse {
  access_token: string
  token_type: string
  refresh_token: string      // 新增
  user: RawUser
}

export interface AuthResponse {
  access_token: string
  token_type: string
  refresh_token: string      // 新增
  user: User
}
```

不需要改函数体 — `apiFetch` 返回的 JSON 多一个字段不会影响现有代码。

- [ ] **Step 2: `authStore.ts` — AuthState 加 refreshToken**

```typescript
export interface AuthState {
  token: string | null
  refreshToken: string | null   // 新增
  user: User | null
}
```

`loadState()` 中的校验逻辑不变（`parsed.token && parsed.user`），refreshToken 自动从 JSON 读出。

`login()` 函数签名扩展：

```typescript
export function login(token: string, refreshToken: string, user: User): void {
  const state: AuthState = { token, refreshToken, user }
  currentState = state
  saveState(state)
  for (const fn of listeners) fn()
}
```

新增 `getRefreshToken()` 导出：

```typescript
export function getRefreshToken(): string | null {
  return ensureLoaded().refreshToken
}
```

`resetAuthStore()` 无需改动。

- [ ] **Step 3: 运行前端 lint 确认无类型错误**

```bash
cd frontend && npm run lint
```

- [ ] **Step 4: Commit**

```bash
git add frontend/src/api/authApi.ts frontend/src/features/auth/authStore.ts
git commit -m "feat(frontend): add refreshToken to AuthState and authApi types"
```

---

### Task 8: 前端 — 更新 `useAuth.ts`、`adminApi.ts`、`LoginPage.tsx`

**Files:**
- Modify: `frontend/src/features/auth/useAuth.ts`
- Modify: `frontend/src/api/adminApi.ts`
- Modify: `frontend/src/pages/LoginPage.tsx`

- [ ] **Step 1: `useAuth.ts` — login/register 传递 refreshToken**

`useAuth.ts` 中 `login` callback（L36–39）改为：

```typescript
login: useCallback(async (username: string, password: string) => {
  const res = await loginApi(settings.apiBaseUrl, username, password)
  doLogin(res.access_token, res.refresh_token, res.user)
}, [settings.apiBaseUrl]),
```

`register` callback（L42–47）改为：

```typescript
register: useCallback(async (
  username: string, password: string, displayName?: string,
) => {
  const res = await registerApi(settings.apiBaseUrl, username, password, displayName)
  doLogin(res.access_token, res.refresh_token, res.user)
}, [settings.apiBaseUrl]),
```

导入行更新为解构 `login as doLogin` 保持不变（函数名不同）。

- [ ] **Step 2: `adminApi.ts` — adminLoginApi 返回 AuthResponse**

```typescript
import type { AuthResponse } from './authApi'

// 删除 AdminLoginResponse 接口，adminLoginApi 直接用 AuthResponse
export async function adminLoginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<AuthResponse> {
  return apiFetch<AuthResponse>(baseUrl, '/admin/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}
```

如果 `RawAuthResponse` 在 `authApi.ts` 是私有的，需要在 `authApi.ts` 中也 export 或直接让 `adminLoginApi` 返回 `AuthResponse`（推荐：直接返回 `AuthResponse`，因为后端现在返回相同结构）。

注意：`adminLoginApi` 之前返回 `AdminLoginResponse`（只有 access_token + token_type），没有 `mapUser()` 转换。现在后端返回完整 `AuthResponse`，但前端调用方需要 snake→camelCase 映射。让 `adminLoginApi` 内部也做映射。

```typescript
import type { AuthResponse } from './authApi'
import { apiFetch } from './client'

interface RawAuthResponse {
  access_token: string
  token_type: string
  refresh_token: string
  user: {
    id: number
    username: string
    display_name: string
    avatar: string
    role: 'user' | 'admin'
    created_at: string
  }
}

export async function adminLoginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<AuthResponse> {
  const raw = await apiFetch<RawAuthResponse>(baseUrl, '/admin/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  return {
    access_token: raw.access_token,
    token_type: raw.token_type,
    refresh_token: raw.refresh_token,
    user: {
      id: raw.user.id,
      username: raw.user.username,
      displayName: raw.user.display_name ?? '',
      avatar: raw.user.avatar ?? '',
      role: raw.user.role,
      createdAt: raw.user.created_at ?? '',
    },
  }
}
```

- [ ] **Step 3: `LoginPage.tsx` — 删除 admin 路径 JWT 手动解码**

替换 `handleSubmit` 中 admin 路径的逻辑（L54–64）：

```typescript
if (adminRedirect) {
  // 管理员登录走独立接口 POST /admin/login
  const baseUrl = settings.apiBaseUrl
  const resp = await adminLoginApi(baseUrl, username.trim(), password)
  setAuth(resp.access_token, resp.refresh_token, resp.user)
}
```

删除不再需要的 `atob()` 调用和 JWT payload 手动构造。

- [ ] **Step 4: 运行 lint + 测试**

```bash
cd frontend && npm run lint
```

- [ ] **Step 5: Commit**

```bash
git add frontend/src/features/auth/useAuth.ts frontend/src/api/adminApi.ts frontend/src/pages/LoginPage.tsx
git commit -m "refactor(frontend): adapt login paths — refreshToken pass-through, remove JWT manual decode"
```

---

### Task 9: 前端 — `api/client.ts` 添加 401 自动 token 刷新

**Files:**
- Modify: `frontend/src/api/client.ts`

- [ ] **Step 1: 在 `handleAuthFailure` 前插入 refresh 逻辑**

在 `import { getToken, logout }` 行之后插入新导入：

```typescript
import { getToken, getRefreshToken, login, logout } from '../features/auth/authStore'
```

在 `handleAuthFailure` 函数之前插入刷新函数：

```typescript
let refreshPromise: Promise<string | null> | null = null

async function tryRefreshToken(baseUrl: string): Promise<string | null> {
  const refreshToken = getRefreshToken()
  if (!refreshToken) return null

  // Dedup concurrent refresh attempts
  if (refreshPromise) return refreshPromise

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${baseUrl}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      })
      if (!res.ok) return null
      const body = await res.json() as { access_token: string }
      return body.access_token ?? null
    } catch {
      return null
    } finally {
      refreshPromise = null
    }
  })()

  return refreshPromise
}
```

- [ ] **Step 2: 修改 `apiFetch` 以在 401 时尝试 refresh**

在 `apiFetch` 函数中，在 `if (!response.ok)` 分支之前，不修改。改为在这个分支内部拦截 401：

修改 `apiFetch` 中 `response.ok` 的检查逻辑，在 `handleAuthFailure` 之前插入 refresh 尝试：

```typescript
if (!response.ok) {
  if (response.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/admin/login')) {
    const newToken = await tryRefreshToken(baseUrl)
    if (newToken) {
      // Reconstruct auth state — user stays the same, token changes
      const stored = loadAuthStateForRefresh()
      if (stored?.user) {
        login(newToken, stored.refreshToken ?? '', stored.user)
      }
      // Retry the original request with the new token
      const retryResponse = await fetch(url, withRequestHeaders({
        ...init,
        headers: {
          ...(init?.headers as Record<string, string> ?? {}),
          Authorization: `Bearer ${newToken}`,
        },
      }))
      if (retryResponse.ok) {
        return (await retryResponse.json()) as T
      }
    }
  }
  handleAuthFailure(path, response.status)
  throw new ApiError(response.status, await extractErrorDetail(response))
}
```

需要新增一个 `loadAuthStateForRefresh()` 辅助（或者直接读 localStorage）：

```typescript
function loadAuthStateForRefresh(): { user: { id: number; username: string; displayName: string; avatar: string; role: string; createdAt: string }; refreshToken: string | null } | null {
  try {
    const raw = localStorage.getItem('knowcarp.auth')
    if (raw) {
      const parsed = JSON.parse(raw)
      if (parsed.user) return parsed
    }
  } catch { /* ignore */ }
  return null
}
```

- [ ] **Step 3: 更新 `handleAuthFailure` 注释和签名**

`handleAuthFailure` 本身逻辑不变，只是现在 401 时会先尝试 refresh 再进入这个函数。

- [ ] **Step 4: 运行 lint**

```bash
cd frontend && npm run lint
```

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/client.ts
git commit -m "feat(frontend): add automatic 401 token refresh to api client"
```

---

### Task 10: 全栈 — 启动验证 + 最终确认

- [ ] **Step 1: 运行后端全量测试**

```bash
cd backend && python -m pytest tests/ -v
```

Expected: 全部 PASS

- [ ] **Step 2: 运行前端全量测试**

```bash
cd frontend && npm run test
```

Expected: 全部 PASS

- [ ] **Step 3: 手动启动验证**

```bash
# 终端 1：后端
cd backend && python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011

# 终端 2：前端
cd frontend && npm run dev
```

验证步骤：
1. 注册新用户 → 登录 → 确认可以正常使用
2. 管理员登录 `/admin/login` → 确认返回 user + refresh_token
3. 管理员用 `/auth/login` → 确认也能登录
4. 非管理员用 `/admin/login` → 确认被拒绝

- [ ] **Step 4: 最终 commit（如有残留改动）**

```bash
git status
git add -A
git commit -m "chore: final verification pass"
```
