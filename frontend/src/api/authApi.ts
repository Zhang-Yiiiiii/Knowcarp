// 认证 API 封装：注册、登录、获取当前用户信息

import { apiFetch } from './client'
import type { User } from '../features/auth/authStore'

// ---- 后端响应类型 ----

interface AuthResponse {
  access_token: string
  token_type: string
  user: User
}

/** POST /auth/register — 注册新用户并自动登录。 */
export async function registerApi(
  baseUrl: string,
  username: string,
  password: string,
  displayName?: string,
): Promise<AuthResponse> {
  return apiFetch<AuthResponse>(baseUrl, '/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      username,
      password,
      display_name: displayName || '',
    }),
  })
}

/** POST /auth/login — 用户/管理员登录。 */
export async function loginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<AuthResponse> {
  return apiFetch<AuthResponse>(baseUrl, '/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

/** GET /auth/me — 获取当前用户信息。 */
export async function getMeApi(
  baseUrl: string,
  token: string,
): Promise<User> {
  return apiFetch<User>(baseUrl, '/auth/me', {
    headers: { Authorization: `Bearer ${token}` },
  })
}
