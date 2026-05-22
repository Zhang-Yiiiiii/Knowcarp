import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { PostsPage } from './PostsPage'

function fakeFetch(body: unknown, init: { ok?: boolean; status?: number } = {}) {
  return vi.fn().mockResolvedValue({
    ok: init.ok ?? true,
    status: init.status ?? 200,
    json: async () => body,
  })
}

function LocationProbe() {
  const location = useLocation()
  return <output aria-label="当前路径">{`${location.pathname}${location.search}`}</output>
}

function renderPostsPage() {
  return render(
    <MemoryRouter initialEntries={['/posts']}>
      <Routes>
        <Route path="/posts" element={<PostsPage />} />
        <Route path="/chat" element={<LocationProbe />} />
      </Routes>
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('PostsPage', () => {
  it('展示热搜排行榜并加载真实热点问题', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch({ items: [{ question: '食堂几点关门？', count: 3 }] }),
    )

    renderPostsPage()

    expect(screen.getByRole('heading', { name: '热搜排行榜' })).toBeInTheDocument()
    expect(screen.getByText('热搜加载中...')).toBeInTheDocument()
    expect(await screen.findByText('食堂几点关门？')).toBeInTheDocument()
    expect(screen.getByText('3 次')).toBeInTheDocument()
  })

  it('热点问题为空时显示空状态', async () => {
    vi.stubGlobal('fetch', fakeFetch({ items: [] }))

    renderPostsPage()

    expect(await screen.findByText('暂无热搜问题')).toBeInTheDocument()
  })

  it('热点问题请求失败时显示错误提示', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch({ detail: '热点统计暂不可用' }, { ok: false, status: 503 }),
    )

    renderPostsPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('热点统计暂不可用')
  })

  it('点击热搜项跳转到带 draft 参数的聊天页', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch({ items: [{ question: '宿舍报修怎么申请？', count: 2 }] }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: /宿舍报修怎么申请？/ }))

    await waitFor(() => {
      expect(screen.getByLabelText('当前路径')).toHaveTextContent(
        '/chat?draft=%E5%AE%BF%E8%88%8D%E6%8A%A5%E4%BF%AE%E6%80%8E%E4%B9%88%E7%94%B3%E8%AF%B7%EF%BC%9F',
      )
    })
  })
})
