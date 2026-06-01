import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { NotificationItem } from '../api/types'

// 模拟通知数据
function mockNotifs(overrides: Record<string, unknown>[] = []) {
  return overrides.map((n, i) => ({
    id: i + 1,
    type: 'like',
    title: '通知标题',
    content: '通知内容',
    is_read: false,
    created_at: new Date().toISOString(),
    post_id: 'post-1',
    sender_user_id: 2,
    sender_name: '张三',
    ...n,
  }))
}

function setupHookMock(overrides: Record<string, unknown> = {}) {
  const notifs = (overrides.notifications as NotificationItem[]) || mockNotifs([
    { id: 1, type: 'like', title: '张三 赞了你', is_read: false },
    { id: 2, type: 'comment', title: '李四 评论了', is_read: true },
  ])
  vi.doMock('../features/notifications/useNotifications', () => ({
    useNotifications: () => ({
      notifications: notifs,
      unreadCount: overrides.unreadCount ?? notifs.filter((n: NotificationItem) => !n.is_read).length,
      markAsRead: overrides.markAsRead ?? vi.fn(),
      markAllAsRead: overrides.markAllAsRead ?? vi.fn(),
      loading: false,
      error: null,
    }),
  }))
  vi.doMock('../features/auth/useAuth', () => ({
    useAuth: () => ({
      isAuthenticated: overrides.isAuthenticated !== false,
      userId: 1,
      isAdmin: false,
      user: { id: 1, username: 'test', displayName: '测试', avatar: '', role: 'user', createdAt: '' },
      token: 't',
      username: 'test',
      displayName: '测试',
      avatar: '',
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      getToken: () => 't',
    }),
  }))
}

beforeEach(() => {
  vi.resetModules()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('NotificationBell', () => {
  it('显示铃铛图标', async () => {
    setupHookMock({ isAuthenticated: true, unreadCount: 0 })
    const { NotificationBell: Bell } = await import('./NotificationBell')
    render(<MemoryRouter><Bell /></MemoryRouter>)
    expect(screen.getByLabelText('消息通知')).toBeInTheDocument()
  })

  it('有未读时显示红色徽章数字', async () => {
    setupHookMock({ isAuthenticated: true, unreadCount: 3 })
    const { NotificationBell: Bell } = await import('./NotificationBell')
    render(<MemoryRouter><Bell /></MemoryRouter>)
    expect(screen.getByText('3')).toBeInTheDocument()
  })

  it('未读为 0 时不显示徽章', async () => {
    setupHookMock({ isAuthenticated: true, unreadCount: 0 })
    const { NotificationBell: Bell } = await import('./NotificationBell')
    render(<MemoryRouter><Bell /></MemoryRouter>)
    expect(screen.queryByText('0')).not.toBeInTheDocument()
  })

  it('点击铃铛打开下拉面板', async () => {
    setupHookMock({ isAuthenticated: true, unreadCount: 2 })
    const { NotificationBell: Bell } = await import('./NotificationBell')
    render(<MemoryRouter><Bell /></MemoryRouter>)
    await userEvent.setup().click(screen.getByLabelText('消息通知'))
    expect(screen.getByText('消息')).toBeInTheDocument()
  })

  it('下拉面板含全部已读和查看全部按钮', async () => {
    setupHookMock({ isAuthenticated: true, unreadCount: 1 })
    const { NotificationBell: Bell } = await import('./NotificationBell')
    render(<MemoryRouter><Bell /></MemoryRouter>)
    await userEvent.setup().click(screen.getByLabelText('消息通知'))
    expect(screen.getByText('全部已读')).toBeInTheDocument()
    expect(screen.getByText('查看全部消息')).toBeInTheDocument()
  })
})
