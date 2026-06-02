import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SettingsPage } from './SettingsPage'
import { SETTINGS_STORAGE_KEY } from '../features/settings/settingsStore'

function Wrapper({ children }: { children: ReactNode }) {
  return <MemoryRouter>{children}</MemoryRouter>
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.removeAttribute('data-theme')
  document.documentElement.removeAttribute('data-accent')
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('SettingsPage', () => {
  it('切换聊天流式输出开关会写入本地存储', async () => {
    const user = userEvent.setup()
    render(<SettingsPage />, { wrapper: Wrapper })

    const streamSwitch = screen.getByRole('switch', { name: '聊天流式输出' })
    expect(streamSwitch).toHaveAttribute('aria-checked', 'false')

    await user.click(streamSwitch)

    expect(streamSwitch).toHaveAttribute('aria-checked', 'true')
    expect(localStorage.getItem(SETTINGS_STORAGE_KEY)).toContain(
      '"chatStreamEnabled":true',
    )
  })

  it('切换深色模式开关会更新主题', async () => {
    const user = userEvent.setup()
    render(<SettingsPage />, { wrapper: Wrapper })

    const themeSwitch = screen.getByRole('switch', { name: '深色模式' })
    expect(themeSwitch).toHaveAttribute('aria-checked', 'false')

    await user.click(themeSwitch)

    expect(themeSwitch).toHaveAttribute('aria-checked', 'true')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('修改并保存后端地址后写入本地存储', async () => {
    const user = userEvent.setup()
    render(<SettingsPage />, { wrapper: Wrapper })

    const input = screen.getByLabelText('后端服务地址')
    await user.clear(input)
    await user.type(input, 'http://10.0.0.5:8011')

    const saveButton = screen.getByRole('button', { name: '保存地址' })
    expect(saveButton).toBeEnabled()
    await user.click(saveButton)

    expect(localStorage.getItem(SETTINGS_STORAGE_KEY)).toContain('10.0.0.5')
  })

  it('拒绝把前端开发服务器地址保存为后端地址', async () => {
    const user = userEvent.setup()
    render(<SettingsPage />, { wrapper: Wrapper })

    const input = screen.getByLabelText('后端服务地址')
    await user.clear(input)
    await user.type(input, 'http://localhost:5173')
    await user.click(screen.getByRole('button', { name: '保存地址' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '请输入后端服务地址，不要使用前端页面地址。',
    )
    expect(localStorage.getItem(SETTINGS_STORAGE_KEY)).not.toContain('localhost:5173')
  })

  it('选择主题色后更新文档的 data-accent', async () => {
    const user = userEvent.setup()
    render(<SettingsPage />, { wrapper: Wrapper })

    await user.click(screen.getByRole('button', { name: '沧海' }))

    expect(document.documentElement.dataset.accent).toBe('ocean')
  })

  it('测试连接成功时提示连接正常', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ status: 'ok', environment: 'development' }),
      }),
    )
    const user = userEvent.setup()
    render(<SettingsPage />, { wrapper: Wrapper })

    await user.click(screen.getByRole('button', { name: '测试连接' }))

    expect(await screen.findByText(/连接正常/)).toBeInTheDocument()
  })
})
