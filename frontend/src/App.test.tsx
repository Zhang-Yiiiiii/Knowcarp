import { beforeEach, describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { App } from './App'

beforeEach(() => {
  localStorage.clear()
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

  it('/posts 渲染帖子占位页', () => {
    renderApp('/posts')
    expect(screen.getByText('帖子功能开发中')).toBeInTheDocument()
  })

  it('/settings 渲染设置板块', () => {
    renderApp('/settings')
    expect(screen.getByRole('heading', { name: '设置' })).toBeInTheDocument()
  })

  it('未知路径回退到聊天板块', () => {
    renderApp('/not-exist')
    expect(screen.getByRole('heading', { name: '聊天' })).toBeInTheDocument()
  })
})
