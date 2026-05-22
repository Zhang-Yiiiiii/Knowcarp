import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { SETTINGS_STORAGE_KEY, resetSettingsStore } from '../features/settings/settingsStore'
import { PostsPage } from './PostsPage'
type FakePathResponse =
  | unknown
  | {
      body: unknown
      ok?: boolean
      status?: number
    }

function fakeFetchByPath(responses: Record<string, FakePathResponse>) {
  return vi.fn((input: string | URL | Request) => {
    const url = requestUrl(input)
    const pathname = new URL(url).pathname
    const entry = responses[pathname]

    if (entry === undefined) {
      return Promise.reject(new Error(`Unexpected request: ${url}`))
    }

    const isStructured =
      typeof entry === 'object' &&
      entry !== null &&
      'body' in entry &&
      !Array.isArray(entry)
    const response = isStructured
      ? (entry as { body: unknown; ok?: boolean; status?: number })
      : { body: entry }

    return Promise.resolve({
      ok: response.ok ?? true,
      status: response.status ?? 200,
      json: async () => response.body,
    })
  })
}

function requestUrl(input: string | URL | Request): string {
  if (typeof input === 'string') {
    return input
  }
  return input instanceof URL ? input.toString() : input.url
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
  localStorage.clear()
  resetSettingsStore()
})

describe('PostsPage', () => {
  it('首次渲染显示推荐加载状态', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => undefined)))

    renderPostsPage()

    expect(screen.getByText('推荐加载中...')).toBeInTheDocument()
  })

  it('成功时渲染推荐标题、帖主和理由，并隐藏板块与推荐分', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-1',
              title: '宿舍报修怎么申请？',
              board: 'dorm',
              reco_score: 0.87,
              reason: '根据你的搜索与阅读兴趣推荐',
            },
          ],
        },
        '/qa/hot-questions': { items: [] },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('宿舍报修怎么申请？')).toBeInTheDocument()
    expect(screen.getByText('宿舍互助员')).toBeInTheDocument()
    expect(screen.queryByText('板块 dorm')).not.toBeInTheDocument()
    expect(screen.queryByText('推荐分 0.87')).not.toBeInTheDocument()
    expect(screen.getByText('根据你的搜索与阅读兴趣推荐')).toBeInTheDocument()
  })

  it('推荐列表为空时显示推荐空状态', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
        '/qa/hot-questions': { items: [] },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('暂无推荐帖子')).toBeInTheDocument()
  })

  it('推荐接口 503 时展示 demo 推荐并提示演示数据，热搜仍正常渲染', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          body: { detail: '推荐服务尚未接入真实数据，请稍后再试。' },
          ok: false,
          status: 503,
        },
        '/qa/hot-questions': {
          items: [{ question: '食堂几点关门？', count: 3 }],
        },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('当前为演示推荐数据')).toBeInTheDocument()
    expect(screen.getByText('推荐服务尚未接入真实数据，请稍后再试。')).toBeInTheDocument()
    expect(screen.getByText('校园跑腿和打印材料怎么更省时间？')).toBeInTheDocument()
    expect(screen.getByText('校园跑腿通')).toBeInTheDocument()
    expect(screen.queryByText('板块 service')).not.toBeInTheDocument()
    expect(screen.queryByText(/推荐分/)).not.toBeInTheDocument()
    expect(await screen.findByText('食堂几点关门？')).toBeInTheDocument()
    expect(screen.getByText('3 次')).toBeInTheDocument()
  })

  it('展示热搜排行榜并加载真实热点问题', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
        '/qa/hot-questions': {
          items: [{ question: '食堂几点关门？', count: 3 }],
        },
      }),
    )

    renderPostsPage()

    expect(screen.getByRole('heading', { name: '热搜排行榜' })).toBeInTheDocument()
    expect(screen.getByText('热搜加载中...')).toBeInTheDocument()
    expect(await screen.findByText('食堂几点关门？')).toBeInTheDocument()
    expect(screen.getByText('3 次')).toBeInTheDocument()
  })

  it('热点问题为空时显示空状态', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
        '/qa/hot-questions': { items: [] },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('暂无热搜问题')).toBeInTheDocument()
  })

  it('热点问题请求失败时显示错误提示', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
        '/qa/hot-questions': {
          body: { detail: '热点统计暂不可用' },
          ok: false,
          status: 503,
        },
      }),
    )

    renderPostsPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('热点统计暂不可用')
  })

  it('点击热搜项跳转到带 draft 参数的聊天页', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
        '/qa/hot-questions': {
          items: [{ question: '宿舍报修怎么申请？', count: 2 }],
        },
      }),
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

  it('点击推荐卡片显示帖子详情占位且不离开帖子页', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-2',
              title: '图书馆借阅区晚上几点关门？',
              board: 'library',
              reco_score: 0.92,
              reason: '近期热门',
            },
          ],
        },
        '/qa/hot-questions': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(
      await screen.findByRole('button', { name: /图书馆借阅区晚上几点关门？/ }),
    )

    expect(screen.getByRole('status')).toHaveTextContent(
      '帖子详情暂未开放：图书馆借阅区晚上几点关门？',
    )
  })

  it('最新 tab 为禁用态，不触发最新请求', async () => {
    localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({
        apiBaseUrl: 'http://api.test',
        userId: 'web-1',
        theme: 'light',
        accent: 'koi',
      }),
    )
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': { items: [] },
      '/qa/hot-questions': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(screen.getByRole('tab', { name: '最新' }))
    await screen.findByText('暂无推荐帖子')

    const urls = fetchMock.mock.calls.map(([url]) => String(url))
    expect(screen.getByRole('tab', { name: '最新' })).toBeDisabled()
    expect(urls).toHaveLength(2)
    expect(urls).not.toContain(expect.stringContaining('latest'))
  })
})
