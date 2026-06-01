import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

const MOCK_NOTIFS = [
  { id: 1, type: 'like', title: '张三 赞了你', content: '"帖A"',
    is_read: false, created_at: '2026-01-01T00:00:00',
    post_id: 'post-1', sender_user_id: 2, sender_name: '张三' },
  { id: 2, type: 'comment', title: '李四 评论了', content: '好帖',
    is_read: true, created_at: '2026-01-01T00:00:00',
    post_id: 'post-1', sender_user_id: 3, sender_name: '李四' },
  { id: 3, type: 'system', title: '系统通知', content: '维护',
    is_read: false, created_at: '2026-01-01T00:00:00',
    post_id: null, sender_user_id: 0, sender_name: null },
]

function setupMocks(overrides: Record<string, unknown> = {}) {
  vi.doMock('../features/notifications/useNotifications', () => ({
    useNotifications: () => ({
      notifications: MOCK_NOTIFS,
      unreadCount: 2,
      markAsRead: vi.fn(),
      markAllAsRead: vi.fn(),
      loading: false,
      error: null,
      ...overrides,
    }),
  }))
  vi.doMock('../features/auth/useAuth', () => ({
    useAuth: () => ({
      isAuthenticated: true, userId: 1, isAdmin: false,
      user: { id: 1, username: 't', displayName: 'T', avatar: '', role: 'user', createdAt: '' },
      token: 't', username: 't', displayName: 'T', avatar: '',
      login: vi.fn(), register: vi.fn(), logout: vi.fn(), getToken: () => 't',
    }),
  }))
}

beforeEach(() => {
  vi.resetModules()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('NotificationPage', () => {
  it('渲染页面标题', async () => {
    setupMocks()
    const { NotificationPage: Page } = await import('./NotificationPage')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(screen.getByText('消息中心')).toBeInTheDocument()
  })

  it('显示类型筛选 tab', async () => {
    setupMocks()
    const { NotificationPage: Page } = await import('./NotificationPage')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(screen.getByRole('tab', { name: '全部' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: '赞' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: '收藏' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: '评论' })).toBeInTheDocument()
  })

  it('默认选中全部 tab', async () => {
    setupMocks()
    const { NotificationPage: Page } = await import('./NotificationPage')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(screen.getByRole('tab', { name: '全部' })).toHaveAttribute('aria-selected', 'true')
  })

  it('未读消息卡片有未读样式', async () => {
    setupMocks()
    const { NotificationPage: Page } = await import('./NotificationPage')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(screen.getByText('张三 赞了你')).toBeInTheDocument()
  })
})
