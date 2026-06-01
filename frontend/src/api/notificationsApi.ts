// 通知 API 封装。需要认证，未登录时不调用。
// 写操作通过 authApi 模式的 Bearer token 鉴权。

import { getToken } from '../features/auth/authStore'
import { apiFetch } from './client'
import type {
  NotificationListResponse,
  UnreadCountResponse,
} from './types'

/** 构造带 Authorization header 的 RequestInit。 */
function authHeaders(init?: RequestInit): RequestInit {
  const token = getToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init?.headers as Record<string, string> | undefined ?? {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  return { ...init, headers }
}

/** 获取当前用户通知列表。 */
export async function fetchNotifications(
  baseUrl: string,
  options: { type?: string; page?: number; page_size?: number } = {},
): Promise<NotificationListResponse> {
  const params = new URLSearchParams()
  if (options.type && options.type !== 'all') params.set('type', options.type)
  if (options.page) params.set('page', String(options.page))
  if (options.page_size) params.set('page_size', String(options.page_size))
  const qs = params.toString()
  return apiFetch<NotificationListResponse>(
    baseUrl,
    `/notifications${qs ? `?${qs}` : ''}`,
    { method: 'GET', ...authHeaders() },
  )
}

/** 获取未读通知数量。 */
export async function fetchUnreadCount(
  baseUrl: string,
): Promise<UnreadCountResponse> {
  return apiFetch<UnreadCountResponse>(
    baseUrl,
    '/notifications/unread-count',
    { method: 'GET', ...authHeaders() },
  )
}

/** 标记单条通知已读。 */
export async function markNotificationRead(
  baseUrl: string,
  notificationId: number,
): Promise<void> {
  await apiFetch<{ ok: boolean }>(
    baseUrl,
    `/notifications/${notificationId}/read`,
    { method: 'POST', ...authHeaders() },
  )
}

/** 标记全部通知已读，可选按类型过滤（用于关闭通知开关后清理历史未读）。 */
export async function markAllNotificationsRead(
  baseUrl: string,
  type?: string,
): Promise<void> {
  const qs = type ? `?type=${encodeURIComponent(type)}` : ''
  await apiFetch<{ ok: boolean }>(
    baseUrl,
    `/notifications/read-all${qs}`,
    { method: 'POST', ...authHeaders() },
  )
}
