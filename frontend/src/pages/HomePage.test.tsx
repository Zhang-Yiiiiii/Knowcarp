import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

function setupMocks(overrides: Record<string, unknown> = {}) {
  vi.doMock('../features/auth/useAuth', () => ({
    useAuth: () => ({
      isAuthenticated: false,
      userId: null,
      isAdmin: false,
      user: null,
      token: null,
      username: null,
      displayName: '游客',
      avatar: '',
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      getToken: () => null,
      ...overrides,
    }),
  }))
}

beforeEach(() => {
  vi.resetModules()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('HomePage', () => {
  it('未登录时渲染品牌文案与 CTA', async () => {
    setupMocks()
    const { HomePage } = await import('./HomePage')
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<HomePage />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { name: '博学小鲤' })).toBeInTheDocument()
    expect(screen.getByText('KNOWCARP')).toBeInTheDocument()
    expect(screen.getByText('开始使用')).toBeInTheDocument()
  })

  it('已登录时重定向到 /chat', async () => {
    setupMocks({ isAuthenticated: true, token: 't' })
    const { HomePage } = await import('./HomePage')
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/chat" element={<div>聊天板块</div>} />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('聊天板块')).toBeInTheDocument()
    expect(screen.queryByText('开始使用')).not.toBeInTheDocument()
  })
})
