import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { App } from './App'

beforeEach(() => {
  localStorage.clear?.()
})

function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('App 路由', () => {
  it('/chat 渲染聊天板块', () => {
    renderApp('/chat')
    expect(screen.getByRole('heading', { name: '聊天' })).toBeInTheDocument()
  })

  it('/posts 渲染帖子与推荐关注板块', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ items: [] }),
      }),
    )

    renderApp('/posts')
    expect(screen.getByRole('heading', { name: '帖子' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '推荐关注' })).toBeInTheDocument()
  })

  it('/settings 渲染设置板块', () => {
    renderApp('/settings')
    expect(screen.getByRole('heading', { name: '设置' })).toBeInTheDocument()
  })

  it('未知路径回退到聊天板块', () => {
    renderApp('/not-exist')
    expect(screen.getByRole('heading', { name: '聊天' })).toBeInTheDocument()
  })

  it('帖子详情路径回退到聊天板块', () => {
    renderApp('/posts/post-1')
    expect(screen.getByRole('heading', { name: '聊天' })).toBeInTheDocument()
  })
})
