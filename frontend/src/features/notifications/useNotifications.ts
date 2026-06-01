// 通知 Hook：封装 store 订阅，提供未读计数、已读标记和按偏好处理。
// 关闭类型的通知仍显示在列表中但强制已读，确保不出现未读小红点。
// 依赖 useAuth 获取认证状态，未登录时不拉取数据。

import { useCallback, useEffect, useSyncExternalStore } from 'react'
import {
  getCachedUnreadCount,
  getNotificationsError,
  getNotificationsSnapshot,
  isAllReadInProgress,
  isNotificationsLoading,
  loadNotifications,
  markAllRead,
  markNotificationRead,
  refreshUnreadCount,
  subscribeNotifications,
} from './notificationStore'
import { useAuth } from '../auth/useAuth'
import { useSettings } from '../settings/useSettings'
import type { NotificationItem } from '../../api/types'

export function useNotifications() {
  const notifications = useSyncExternalStore(
    subscribeNotifications,
    getNotificationsSnapshot,
  )
  const { isAuthenticated } = useAuth()
  const { settings } = useSettings()

  const loading = isNotificationsLoading()
  const error = getNotificationsError()

  // 登录后首次加载或 settings.apiBaseUrl 变化时拉取通知
  useEffect(() => {
    if (isAuthenticated && settings.apiBaseUrl) {
      loadNotifications(settings.apiBaseUrl)
    }
  }, [isAuthenticated, settings.apiBaseUrl])

  // 每 10 秒轮询未读计数，变化时自动刷新列表
  // 全部已读操作进行中时跳过，避免乐观更新被后端旧数据覆盖
  useEffect(() => {
    if (!isAuthenticated || !settings.apiBaseUrl) return
    const id = setInterval(async () => {
      if (isAllReadInProgress()) return
      const prev = getCachedUnreadCount()
      await refreshUnreadCount(settings.apiBaseUrl)
      const curr = getCachedUnreadCount()
      if (curr !== prev) {
        loadNotifications(settings.apiBaseUrl)
      }
    }, 1_000)
    return () => clearInterval(id)
  }, [isAuthenticated, settings.apiBaseUrl])

  // 判断某类通知是否启用：system 类型始终启用
  function isTypeEnabled(type: string): boolean {
    switch (type) {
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
  }

  // 关闭类型的通知仍显示在下拉列表中，但强制标记为已读状态，
  // 确保不会出现未读小红点。开启之前的消息都视为已读。
  const processedNotifications = notifications.map((n: NotificationItem) => {
    if (!isTypeEnabled(n.type)) {
      return { ...n, is_read: true }
    }
    return n
  })

  // 未读计数基于处理后的通知列表计算，关闭类型不计入。
  const unreadCount = processedNotifications.filter((n) => !n.is_read).length

  const markAsRead = useCallback(
    (id: number) => {
      if (settings.apiBaseUrl) {
        markNotificationRead(settings.apiBaseUrl, id)
      }
    },
    [settings.apiBaseUrl],
  )

  const markAllAsRead = useCallback(() => {
    if (settings.apiBaseUrl) {
      markAllRead(settings.apiBaseUrl)
    }
  }, [settings.apiBaseUrl])

  return {
    /** 按偏好处理后的通知列表（关闭类型的通知仍显示但强制已读） */
    notifications: processedNotifications,
    /** 未读数量 */
    unreadCount,
    /** 加载中 */
    loading,
    /** 错误信息 */
    error,
    /** 标记单条为已读 */
    markAsRead,
    /** 全部标记为已读 */
    markAllAsRead,
  }
}
