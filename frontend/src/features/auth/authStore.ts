// 认证状态管理：JWT + 完整用户对象，useSyncExternalStore 响应式。
// Ref: LobeChat LobeUser 数据结构 + Auth Slice 接口

export const AUTH_STORAGE_KEY = 'knowcarp.auth'

// ---- 类型 (对齐 LobeChat LobeUser) ----

export interface User {
  id: number
  username: string
  displayName: string
  avatar: string
  role: 'user' | 'admin'
  createdAt: string
}

export interface AuthState {
  token: string | null
  refreshToken: string | null
  user: User | null
}

// ---- 持久化 ----

function loadState(): AuthState {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as AuthState
      if (parsed.token && parsed.user) return parsed
    }
  } catch { /* ignore corrupt data */ }
  return { token: null, refreshToken: null, user: null }
}

function saveState(state: AuthState): void {
  try {
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(state))
  } catch { /* silent */ }
}

// ---- 响应式 store (useSyncExternalStore 模式) ----

let currentState: AuthState | null = null
const listeners = new Set<() => void>()

function ensureLoaded(): AuthState {
  if (currentState === null) currentState = loadState()
  return currentState
}

export function getAuthSnapshot(): AuthState {
  return ensureLoaded()
}

export function subscribeAuth(listener: () => void): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

// ---- 公开操作 (对齐 LobeChat Auth Slice: login / logout / updateUser) ----

export function login(token: string, refreshToken: string, user: User): void {
  const state: AuthState = { token, refreshToken, user }
  currentState = state
  saveState(state)
  for (const fn of listeners) fn()
}

export function logout(): void {
  const state: AuthState = { token: null, refreshToken: null, user: null }
  currentState = state
  saveState(state)
  for (const fn of listeners) fn()
}

/** 本地更新用户资料（无需重新登录）。 */
export function updateUser(partial: Partial<User>): void {
  if (!currentState?.user) return
  currentState = {
    ...currentState,
    user: { ...currentState.user, ...partial },
  }
  saveState(currentState)
  for (const fn of listeners) fn()
}

export function getToken(): string | null {
  return ensureLoaded().token
}

export function getRefreshToken(): string | null {
  return ensureLoaded().refreshToken ?? null
}

export function resetAuthStore(): void {
  currentState = null
  listeners.clear()
}
