// 通知状态管理：内存 store + useSyncExternalStore 订阅模式。
// 数据来源为后端 API，通过 fetchNotifications 初始化。

import type { NotificationItem } from '../../api/types'
import {
  fetchNotifications,
  fetchUnreadCount,
  markAllNotificationsRead,
  markNotificationRead as apiMarkRead,
} from '../../api/notificationsApi'

let notifications: NotificationItem[] = []
let notificationSnapshot: NotificationItem[] = []  // 稳定快照缓存，数据不变时返回同一引用
let unreadCount = 0
let loading = false
let error: string | null = null
let allReadInProgress = false  // 全部已读进行中时抑制轮询刷新
const listeners = new Set<() => void>()

function notifyListeners(): void {
  notificationSnapshot = [...notifications]  // 通知前更新快照缓存
  for (const listener of listeners) {
    listener()
  }
}

/** useSyncExternalStore 的快照读取。返回缓存引用，仅在数据变更后重建。 */
export function getNotificationsSnapshot(): NotificationItem[] {
  return notificationSnapshot
}

/** useSyncExternalStore 的订阅注册。 */
export function subscribeNotifications(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** 获取当前加载状态。 */
export function isNotificationsLoading(): boolean {
  return loading
}

/** 获取当前错误信息。 */
export function getNotificationsError(): string | null {
  return error
}

/** 从后端拉取通知列表（需提供 API 地址和 token）。 */
export async function loadNotifications(
  baseUrl: string,
  options: { type?: string; page?: number; page_size?: number } = {},
): Promise<void> {
  loading = true
  error = null
  notifyListeners()
  try {
    const res = await fetchNotifications(baseUrl, options)
    notifications = res.items
    // 同时刷新未读计数
    try {
      const countRes = await fetchUnreadCount(baseUrl)
      unreadCount = countRes.unread_count
    } catch { /* unread count 失败不影响列表 */ }
  } catch (err: unknown) {
    error = err instanceof Error ? err.message : '通知加载失败'
    notifications = []
  } finally {
    loading = false
    notifyListeners()
  }
}

/** 获取当前未读计数（优先用缓存，避免重复请求）。 */
export function getCachedUnreadCount(): number {
  return unreadCount
}

/** 从后端刷新未读计数。 */
export async function refreshUnreadCount(baseUrl: string): Promise<void> {
  try {
    const res = await fetchUnreadCount(baseUrl)
    unreadCount = res.unread_count
    notifyListeners()
  } catch { /* ignore */ }
}

/** 标记单条通知为已读。 */
export async function markNotificationRead(
  apiBaseUrl: string,
  id: number,
): Promise<void> {
  // 立即更新本地状态（乐观更新）
  const found = notifications.find((n) => n.id === id)
  if (found && !found.is_read) {
    found.is_read = true
    unreadCount = Math.max(0, unreadCount - 1)
    notifyListeners()
  }
  // 异步通知后端
  try {
    await apiMarkRead(apiBaseUrl, id)
  } catch { /* 本地已更新，后端失败可容忍 */ }
}

/** 一键标记所有通知为已读，可选按类型过滤。 */
export async function markAllRead(apiBaseUrl: string, type?: string): Promise<void> {
  // 乐观更新：指定 type 时只标记该类型为已读
  if (type) {
    for (const item of notifications) {
      if (item.type === type) {
        item.is_read = true
      }
    }
    unreadCount = notifications.filter((n) => !n.is_read).length
  } else {
    for (const item of notifications) {
      item.is_read = true
    }
    unreadCount = 0
  }
  allReadInProgress = true
  notifyListeners()
  // 异步通知后端
  try {
    await markAllNotificationsRead(apiBaseUrl, type)
  } catch { /* ignore */ }
  allReadInProgress = false
}

/** 全部已读操作是否进行中（轮询用）。 */
export function isAllReadInProgress(): boolean {
  return allReadInProgress
}

/** 重置进程内 store（供测试隔离使用）。 */
export function resetNotificationStore(): void {
  notifications = []
  notificationSnapshot = []
  unreadCount = 0
  loading = false
  error = null
  allReadInProgress = false
  listeners.clear()
}
