import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  getCachedUnreadCount,
  getNotificationsSnapshot,
  isNotificationsLoading,
  loadNotifications,
  markAllRead,
  markNotificationRead,
  resetNotificationStore,
} from './notificationStore'

const NOTIF_RES = {
  items: [
    { id: 1, type: 'like', title: '张三 赞了你', content: '"帖A"',
      is_read: false, created_at: '2026-01-01T00:00:00',
      post_id: 'post-1', sender_user_id: 2, sender_name: '张三' },
    { id: 2, type: 'collect', title: '李四 收藏了', content: '"帖B"',
      is_read: false, created_at: '2026-01-01T00:00:00',
      post_id: 'post-2', sender_user_id: 3, sender_name: '李四' },
    { id: 3, type: 'comment', title: '王五 评论了', content: '说得好',
      is_read: true, created_at: '2026-01-01T00:00:00',
      post_id: 'post-1', sender_user_id: 4, sender_name: '王五' },
  ],
  page: 1,
  page_size: 20,
}

beforeEach(() => {
  resetNotificationStore()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('notificationStore', () => {
  it('初始状态为空且未加载', () => {
    expect(getNotificationsSnapshot()).toEqual([])
    expect(isNotificationsLoading()).toBe(false)
    expect(getCachedUnreadCount()).toBe(0)
  })

  it('加载通知后返回列表和未读数', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve(NOTIF_RES) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve({ unread_count: 2 }) })
    vi.stubGlobal('fetch', fetchMock)

    await loadNotifications('http://api.test')

    expect(getNotificationsSnapshot()).toHaveLength(3)
    expect(getCachedUnreadCount()).toBe(2)
    expect(isNotificationsLoading()).toBe(false)
  })

  it('标记单条已读乐观更新并调后端', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve(NOTIF_RES) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve({ unread_count: 2 }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) })
    vi.stubGlobal('fetch', fetchMock)

    await loadNotifications('http://api.test')
    await markNotificationRead('http://api.test', 1)

    const items = getNotificationsSnapshot()
    expect(items.find((n) => n.id === 1)?.is_read).toBe(true)
  })

  it('全部已读乐观更新并通知后端', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve(NOTIF_RES) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve({ unread_count: 2 }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) })
    vi.stubGlobal('fetch', fetchMock)

    await loadNotifications('http://api.test')
    await markAllRead('http://api.test')

    expect(getCachedUnreadCount()).toBe(0)
    for (const n of getNotificationsSnapshot()) {
      expect(n.is_read).toBe(true)
    }
  })
})
