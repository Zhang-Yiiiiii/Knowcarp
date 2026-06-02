# 管理员登录流程规范化 — 设计文档

> **分支**：`fix/user-login`　|　**日期**：2026-06-01　|　**状态**：approved
>
> 目标：统一 `/auth/login` 和 `/admin/login` 的认证链路，两条路径均查 DB + bcrypt，
> `.env` 凭据仅用于启动时引导 admin 账号。补充 refresh_token，统一限流方式。

## 1. 问题诊断

| 问题 | 当前行为 | 影响 |
|------|----------|------|
| Admin 被 `/auth/login` 硬拦截 | `user.role == "admin"` → 直接 401（假 hash） | 管理员有两套密码概念，永远解不开锁 |
| `/admin/login` 读 `.env` 明文 | 字符串相等比对，DB 密码被 `ensure_admin()` 每日覆盖 | 管理员无法通过应用改密码 |
| 限流方式不一致 | 用户端按 IP；管理员端按 username | 攻击者可换用户名绕过 `/admin/login` 限流 |
| 登录不返回 refresh_token | `AuthResponse` 无此字段，`/auth/refresh` 形同虚设 | Token 过期 = 强制重登 |
| `/admin/login` 不返回 user | 前端 `LoginPage.tsx` 被迫手动 `atob()` 解码 JWT payload | 脆弱，且跳过了类型映射 |

## 2. 目标架构

```
.env (ADMIN_USERNAME / ADMIN_PASSWORD)
  │
  └── 仅启动时：ensure_admin() → 创建/同步 admin 到 users 表（bcrypt 哈希）
                                    │
                               users 表（唯一真实来源）
                                    │
            ┌───────────────────────┴────────────────────────┐
            ▼                                                ▼
     POST /auth/login                                POST /admin/login
     bcrypt 验证                                    bcrypt 验证
     任意 active 用户放行                             仅 role=admin 放行
     → AuthResponse                                 → AuthResponse
       (access_token, refresh_token, user)            (access_token, refresh_token, user)
```

## 3. 后端改动清单

### 3.1 `app/auth/admin.py` — 删除

删除 `verify_admin()` 函数。整个文件只剩一个不再需要的常量比对，直接移除。

### 3.2 `app/auth/rate_limit.py` — 新增工具函数

```python
def get_client_ip(request) -> str:
    """Extract client IP from request, honouring X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client is not None:
        return request.client.host
    return "unknown"
```

### 3.3 `app/models/schemas.py` — AuthResponse 加 refresh_token

```python
class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: str      # 新增
    user: UserPublic
```

### 3.4 `app/api/endpoints/auth.py` — `/auth/login` 重构

- 删除 L100-105（admin 拦截块）
- IP 提取改用 `get_client_ip(request)`
- 成功时签发 `refresh_token`
- 返回变为 `AuthResponse`

### 3.5 `app/api/endpoints/admin.py` — `/admin/login` 重构

- 删除 `from app.auth.admin import verify_admin`
- 改为查 `user_store.get_by_username()` + bcrypt `verify_password()`
- 只放行 `role == 'admin'`
- IP 提取改用 `get_client_ip(request)`
- 成功时签发 `refresh_token` + 返回 `AuthResponse`
- 删除 `from app.persistence.user_store import user_store as us` 的惰性导入，改为顶部导入

### 3.6 不变的部分

- `app/auth/jwt.py` — `create_access_token()` / `create_refresh_token()` 不变
- `app/auth/password.py` — `hash_password()` / `verify_password()` / `fake_verify()` 不变
- `app/auth/rate_limit.py` — `LoginRateLimiter` 类内部不变
- `app/persistence/user_store.py` — `ensure_admin()` 不变
- `app/api/dependencies.py` — 三级鉴权依赖不变

## 4. 前端改动清单

### 4.1 `api/authApi.ts`

```typescript
// AuthResponse 新增字段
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

### 4.2 `api/adminApi.ts`

```typescript
// adminLoginApi 返回类型从简单对象改为 AuthResponse
import type { AuthResponse } from './authApi'

export async function adminLoginApi(...): Promise<AuthResponse> {
  // 返回类型变更，映射逻辑同 authApi
}
```

### 4.3 `features/auth/authStore.ts`

```typescript
export interface AuthState {
  token: string | null
  refreshToken: string | null   // 新增
  user: User | null
}

// login() 签名扩展
export function login(token: string, refreshToken: string, user: User): void

// 持久化 key 不变，内容加 refreshToken
```

### 4.4 `features/auth/useAuth.ts`

```typescript
// login() 适配新签名
login: useCallback(async (username: string, password: string) => {
  const res = await loginApi(...)
  doLogin(res.access_token, res.refresh_token, res.user)
}, [...]),
```

### 4.5 `pages/LoginPage.tsx`

- 删除 admin 路径的 `atob()` JWT 解码（L58-64）
- admin 路径也走统一的 `login()` / `setAuth()` 路径
- `setAuth()` 调用适配新签名

### 4.6 `api/client.ts`

新增 401 自动刷新逻辑：

```
收到 401 → 尝试 POST /auth/refresh (refreshToken)
         → 成功 → 更新 authStore → 重试原请求
         → 失败 → 清空 authStore → 跳转登录页
```

## 5. 安全层统一

```
两个 login endpoint 共用同一套链：

  1. get_client_ip(request)
  2. login_limiter.is_blocked(client_ip)   → 429
  3. user_store.get_by_username()          → 有 → step 4, 无 → fake_verify() → 401
  4. verify_password()                     → 匹配 → step 5, 不匹配 → 401
  5. status == 'active' 检查               → 通过 → step 6, 不通过 → 403
  6. login_limiter.record_success(ip)
  7. create_access_token + create_refresh_token → AuthResponse
```

`/admin/login` 在 step 5 之后多加一层 `role != 'admin'` 拦截。

## 6. 测试补充

现有测试文件 `tests/test_auth_endpoints.py` 不变。新增测试用例：

| 测试 | 断言 |
|------|------|
| `test_admin_can_login_via_auth_login` | 管理员 POST /auth/login → 200 + user.role=admin |
| `test_admin_login_rejects_regular_user` | 普通用户 POST /admin/login → 401 |
| `test_admin_login_returns_full_response` | 管理员 POST /admin/login → 200 + user + refresh_token |
| `test_login_returns_refresh_token` | 任意登录 → response.refresh_token 存在且可 decode |
| `test_admin_login_rate_limit_by_ip` | `/admin/login` 用 IP 限流，非 username |
| `test_admin_login_uses_db_password` | 改 DB 密码后 `/admin/login` 认新密码，不认 .env 旧密码 |

## 7. 不改的部分（明确排除）

- `/auth/register` 行为不变
- `/auth/me` 行为不变
- `/auth/refresh` 内部实现不变（只是登录终于返回 refresh_token 了）
- `ensure_admin()` 启动引导逻辑不变
- `LoginRateLimiter` 内部实现不变
- 前端注册页、个人资料页不变
