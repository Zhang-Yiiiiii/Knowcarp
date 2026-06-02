// 认证 API 封装：注册、登录、获取当前用户信息

import { apiFetch } from './client'
import type { User } from '../features/auth/authStore'

// ---- 后端响应类型 ----
// 后端 UserPublic 用 snake_case（display_name / created_at），前端 User 用 camelCase。
// apiFetch 不做字段转换，必须在此显式映射，否则 displayName / createdAt 为 undefined。

export interface RawUser {
  id: number
  username: string
  display_name: string
  avatar: string
  role: 'user' | 'admin'
  created_at: string
}

export interface RawAuthResponse {
  access_token: string
  token_type: string
  refresh_token: string
  user: RawUser
}

export interface AuthResponse {
  access_token: string
  token_type: string
  refresh_token: string
  user: User
}

function mapUser(raw: RawUser): User {
  return {
    id: raw.id,
    username: raw.username,
    displayName: raw.display_name ?? '',
    avatar: raw.avatar ?? '',
    role: raw.role,
    createdAt: raw.created_at ?? '',
  }
}

/** POST /auth/register — 注册新用户并自动登录。 */
export async function registerApi(
  baseUrl: string,
  username: string,
  password: string,
  displayName?: string,
): Promise<AuthResponse> {
  const raw = await apiFetch<RawAuthResponse>(baseUrl, '/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      username,
      password,
      display_name: displayName || '',
    }),
  })
  return { ...raw, user: mapUser(raw.user) }
}

/** POST /auth/login — 用户/管理员登录。 */
export async function loginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<AuthResponse> {
  const raw = await apiFetch<RawAuthResponse>(baseUrl, '/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  return { ...raw, user: mapUser(raw.user) }
}

/** GET /auth/me — 获取当前用户信息。 */
export async function getMeApi(
  baseUrl: string,
  token: string,
): Promise<User> {
  const raw = await apiFetch<RawUser>(baseUrl, '/auth/me', {
    headers: { Authorization: `Bearer ${token}` },
  })
  return mapUser(raw)
}
