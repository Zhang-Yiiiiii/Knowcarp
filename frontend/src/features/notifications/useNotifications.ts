// 通知 Hook：封装 store 订阅，提供未读计数、已读标记和按偏好过滤。

import { useSyncExternalStore } from 'react'
import {
  getNotificationsSnapshot,
  markAllRead,
  markNotificationRead,
  subscribeNotifications,
} from './notificationStore'
import { useSettings } from '../settings/useSettings'
import type { Notification } from './types'

export function useNotifications() {
  const notifications = useSyncExternalStore(
    subscribeNotifications,
    getNotificationsSnapshot,
  )

  const { settings } = useSettings()

  // 按通知偏好过滤：system 类型始终不过滤
  const filteredNotifications = notifications.filter((n) => {
    switch (n.type) {
      case 'like':
        return settings.notifyLikeEnabled !== false
      case 'collect':
        return settings.notifyCollectEnabled !== false
      case 'comment':
        return settings.notifyCommentEnabled !== false
      case 'system':
        return true
      default:
        return true
    }
  })

  const unreadCount = filteredNotifications.filter((n) => !n.isRead).length

  return {
    /** 按偏好过滤后的通知列表 */
    notifications: filteredNotifications,
    /** 未读数量（按过滤后列表计算） */
    unreadCount,
    /** 标记单条为已读 */
    markAsRead: (id: string) => markNotificationRead(id),
    /** 全部标记为已读 */
    markAllRead: () => markAllRead(),
  } satisfies {
    notifications: Notification[]
    unreadCount: number
    markAsRead: (id: string) => void
    markAllRead: () => void
  }
}
