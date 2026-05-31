// 通知状态管理：内存 store + useSyncExternalStore 订阅模式。
// 当前阶段使用 mock 数据，后续切换到 API 调用只需替换初始化源。

import type { Notification } from './types'
import { generateMockNotifications } from './mockNotifications'

let notifications: Notification[] | null = null
const listeners = new Set<() => void>()

/** 惰性加载通知数据（首次调用时从 mock 生成）。 */
function ensureLoaded(): Notification[] {
  if (notifications === null) {
    notifications = generateMockNotifications()
  }
  return notifications
}

/** useSyncExternalStore 的快照读取。 */
export function getNotificationsSnapshot(): Notification[] {
  return ensureLoaded()
}

/** useSyncExternalStore 的订阅注册。 */
export function subscribeNotifications(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** 标记单条通知为已读。 */
export function markNotificationRead(id: string): void {
  const items = ensureLoaded()
  const found = items.find((n) => n.id === id)
  if (found && !found.isRead) {
    found.isRead = true
    notifyListeners()
  }
}

/** 一键标记所有通知为已读。 */
export function markAllRead(): void {
  const items = ensureLoaded()
  let changed = false
  for (const item of items) {
    if (!item.isRead) {
      item.isRead = true
      changed = true
    }
  }
  if (changed) {
    notifyListeners()
  }
}

function notifyListeners(): void {
  for (const listener of listeners) {
    listener()
  }
}

/** 重置进程内 store（供测试隔离使用）。 */
export function resetNotificationStore(): void {
  notifications = null
  listeners.clear()
}
