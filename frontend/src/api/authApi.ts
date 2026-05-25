// 认证 API 封装：登录、获取当前用户信息

import { apiFetch } from './client'

interface LoginResponse {
  access_token: string
  token_type: string
}

interface UserInfoResponse {
  username: string
  role: string
}

/** POST /auth/login — 管理员登录。 */
export async function loginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<LoginResponse> {
  return apiFetch<LoginResponse>(baseUrl, '/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

/** GET /auth/me — 获取当前用户信息。 */
export async function getMeApi(
  baseUrl: string,
  token: string,
): Promise<UserInfoResponse> {
  return apiFetch<UserInfoResponse>(baseUrl, '/auth/me', {
    headers: { Authorization: `Bearer ${token}` },
  })
}
