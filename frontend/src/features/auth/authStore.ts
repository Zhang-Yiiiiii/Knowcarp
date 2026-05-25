// 认证状态管理：JWT token 持久化 + 响应式 store（useSyncExternalStore）。
// 参考 FastAPI 官方文档 JWT 模式：https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/

const AUTH_STORAGE_KEY = 'knowcarp.auth'

export interface AuthState {
  token: string | null
  username: string | null
  role: string | null
}

/** 从 localStorage 读取认证快照，不可用时返回空状态。 */
function loadAuthState(): AuthState {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as AuthState
      if (parsed.token) return parsed
    }
  } catch {
    // 解析失败时清除损坏数据
  }
  return { token: null, username: null, role: null }
}

/** 持久化认证状态到 localStorage。 */
function saveAuthState(state: AuthState): void {
  try {
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(state))
  } catch {
    // localStorage 不可写时静默降级
  }
}

// ---------- 响应式 store ----------

let currentState: AuthState | null = null
const listeners = new Set<() => void>()

function ensureLoaded(): AuthState {
  if (currentState === null) {
    currentState = loadAuthState()
  }
  return currentState
}

export function getAuthSnapshot(): AuthState {
  return ensureLoaded()
}

export function subscribeAuth(listener: () => void): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

/** 登录成功后写入 token 并通知订阅者。 */
export function setAuth(token: string, username: string, role: string): void {
  const state: AuthState = { token, username, role }
  currentState = state
  saveAuthState(state)
  for (const listener of listeners) { listener() }
}

/** 退出登录：清除 token 并通知订阅者。 */
export function clearAuth(): void {
  const state: AuthState = { token: null, username: null, role: null }
  currentState = state
  saveAuthState(state)
  for (const listener of listeners) { listener() }
}

/** 测试隔离用：重置 store。 */
export function resetAuthStore(): void {
  currentState = null
  listeners.clear()
}

/** 读取当前 token（非响应式，供 apiFetch 等调用）。 */
export function getToken(): string | null {
  return ensureLoaded().token
}
