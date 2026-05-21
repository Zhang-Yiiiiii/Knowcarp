import { beforeEach, describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { MainLayout } from './MainLayout'
import { boards } from '../boards'

beforeEach(() => {
  localStorage.clear()
})

function renderLayout(path = '/chat') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<MainLayout />}>
          <Route path="/chat" element={<div>聊天内容</div>} />
          <Route path="/posts" element={<div>帖子内容</div>} />
          <Route path="/settings" element={<div>设置内容</div>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

describe('MainLayout', () => {
  it('渲染品牌名与三个板块导航', () => {
    renderLayout()

    expect(screen.getByText('博学小鲤')).toBeInTheDocument()
    for (const board of boards) {
      expect(
        screen.getByRole('link', { name: new RegExp(board.label) }),
      ).toBeInTheDocument()
    }
  })

  it('高亮当前所在板块', () => {
    renderLayout('/posts')

    expect(screen.getByRole('link', { name: /帖子/ })).toHaveClass(
      'app-nav-item--active',
    )
  })

  it('在内容区渲染当前子路由', () => {
    renderLayout('/settings')

    expect(screen.getByText('设置内容')).toBeInTheDocument()
  })
})
