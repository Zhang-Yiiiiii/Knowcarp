import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SETTINGS_STORAGE_KEY } from '../features/settings/settingsStore'

function setupMocks() {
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
  localStorage.clear()
  vi.resetModules()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('NotificationSettingsPage', () => {
  it('渲染左侧导航和右侧 FAQ', async () => {
    setupMocks()
    const { NotificationSettingsPage } = await import('./NotificationSettingsPage')
    render(
      <MemoryRouter initialEntries={['/settings/notification']}>
        <NotificationSettingsPage />
      </MemoryRouter>,
    )
    expect(screen.getByText('设置')).toBeInTheDocument()
    expect(screen.getByText('账号与密码')).toBeInTheDocument()
    expect(screen.getByText('消息')).toBeInTheDocument()
    expect(screen.getByText('常见问题')).toBeInTheDocument()
  })

  it('三个通知开关存在且默认为开启状态', async () => {
    setupMocks()
    const { NotificationSettingsPage } = await import('./NotificationSettingsPage')
    render(
      <MemoryRouter initialEntries={['/settings/notification']}>
        <NotificationSettingsPage />
      </MemoryRouter>,
    )
    expect(screen.getByLabelText('点赞通知开关')).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByLabelText('收藏通知开关')).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByLabelText('评论通知开关')).toHaveAttribute('aria-checked', 'true')
  })

  it('开关有 data-checked 属性以驱动 CSS', async () => {
    setupMocks()
    const { NotificationSettingsPage } = await import('./NotificationSettingsPage')
    render(
      <MemoryRouter initialEntries={['/settings/notification']}>
        <NotificationSettingsPage />
      </MemoryRouter>,
    )
    expect(screen.getByLabelText('点赞通知开关')).toHaveAttribute('data-checked', 'true')
  })

  it('切换开关后持久化到 localStorage', async () => {
    setupMocks()
    const { NotificationSettingsPage } = await import('./NotificationSettingsPage')
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/settings/notification']}>
        <NotificationSettingsPage />
      </MemoryRouter>,
    )
    await user.click(screen.getByLabelText('点赞通知开关'))
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY)
    expect(raw).toContain('"notifyLikeEnabled":false')
  })

  it('点击账号与密码导航到 /settings/account 并显示占位内容', async () => {
    setupMocks()
    const { NotificationSettingsPage } = await import('./NotificationSettingsPage')
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/settings/notification']}>
        <NotificationSettingsPage />
      </MemoryRouter>,
    )
    await user.click(screen.getByText('账号与密码'))
    expect(screen.getByText('账号与密码设置将在后续版本中上线。')).toBeInTheDocument()
  })

  it('直接访问 /settings/account 时账户 tab 活跃且占位内容可见', async () => {
    setupMocks()
    const { NotificationSettingsPage } = await import('./NotificationSettingsPage')
    render(
      <MemoryRouter initialEntries={['/settings/account']}>
        <NotificationSettingsPage />
      </MemoryRouter>,
    )
    expect(screen.getByText('账号与密码设置将在后续版本中上线。')).toBeInTheDocument()
  })
})
