/// <reference types="node" />

import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { readFileSync } from 'node:fs'
import { SETTINGS_STORAGE_KEY, resetSettingsStore } from '../features/settings/settingsStore'
import { PostsPage } from './PostsPage'
import * as clipboard from '../utils/clipboard'

// Mock useAuth — authenticated user for write operation tests
vi.mock('../features/auth/useAuth', () => ({
  useAuth: () => ({
    userId: 1,
    isAuthenticated: true,
    isAdmin: false,
    user: { id: 1, username: 'test', displayName: '测试用户', avatar: '', role: 'user' as const, createdAt: '2026-01-01' },
    token: 'test-token',
    username: 'test',
    displayName: '测试用户',
    avatar: '',
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    getToken: () => 'test-token',
  }),
}))
type FakePathResponse =
  | unknown
  | {
      body: unknown
      ok?: boolean
      status?: number
    }

function fakeFetchByPath(responses: Record<string, FakePathResponse>) {
  return vi.fn((input: string | URL | Request, init?: RequestInit) => {
    const url = requestUrl(input)
    const pathname = new URL(url).pathname
    const method = init?.method ?? 'GET'
    const entry = responses[`${method} ${pathname}`] ?? responses[pathname]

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

function useFixedUserId(userId = 'frontend-demo-user') {
  localStorage.setItem(
    SETTINGS_STORAGE_KEY,
    JSON.stringify({
      apiBaseUrl: 'http://127.0.0.1:8011',
      userId,
      theme: 'light',
      accent: 'koi',
    }),
  )
  resetSettingsStore()
}

function readCss(): string {
  return readFileSync('src/index.css', 'utf8')
}

function findCssRuleBlocks(selector: string): string[] {
  const css = readCss()
  const blocks: string[] = []
  let searchFrom = 0

  while (searchFrom < css.length) {
    const selectorIndex = css.indexOf(selector, searchFrom)
    if (selectorIndex === -1) {
      break
    }

    const openBraceIndex = css.indexOf('{', selectorIndex)
    const closeBraceIndex = css.indexOf('}', openBraceIndex)
    blocks.push(css.slice(openBraceIndex + 1, closeBraceIndex))
    searchFrom = closeBraceIndex + 1
  }

  return blocks
}

function hasPostEventCall(
  fetchMock: ReturnType<typeof vi.fn>,
  expected: { postId: string; eventType: string },
): boolean {
  return fetchMock.mock.calls.some(([url, init]) => {
    const requestInit = init as RequestInit | undefined
    if (
      !requestUrl(url as string | URL | Request).includes('/posts/events?user_id=') ||
      requestInit?.method !== 'POST' ||
      typeof requestInit.body !== 'string'
    ) {
      return false
    }
    const body = JSON.parse(requestInit.body) as {
      events?: { post_id: string; event_type: string }[]
    }
    return Boolean(
      body.events?.some(
        (event) =>
          event.post_id === expected.postId &&
          event.event_type === expected.eventType,
      ),
    )
  })
}

afterEach(() => {
  vi.useRealTimers()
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

  it('成功时渲染推荐标题、帖主、内容和互动指标，并隐藏浏览数', async () => {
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
              reason: '来自帖子库的校园信息流',
              content: '宿舍水电问题优先通过后勤报修入口提交，描述清楚楼栋、房号和故障现象。',
              author_name: '宿舍互助员',
              like_count: 73,
              comment_count: 12,
              liked_by_me: false,
              created_at: '2026-05-22T12:00:00+00:00',
            },
          ],
        },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('宿舍报修怎么申请？')).toBeInTheDocument()
    expect(screen.getByText('宿舍互助员')).toBeInTheDocument()
    expect(screen.getByText('2026年5月22日 20:00:00')).toBeInTheDocument()
    expect(screen.queryByText('板块 dorm')).not.toBeInTheDocument()
    expect(screen.queryByText('推荐分 0.87')).not.toBeInTheDocument()
    expect(screen.getByText(/宿舍水电问题优先通过后勤报修入口提交/)).toBeInTheDocument()
    expect(screen.queryByText(/\d+(\.\d+)?k? 浏览/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '♡ 73' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '💬 12' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '转发' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '转发' })).toHaveTextContent('↗')
  })

  it('点击发布提问后显示非全屏填写子界面并校验字数', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(screen.getByRole('button', { name: '发布提问' }))

    const dialog = screen.getByRole('dialog', { name: '发布提问' })
    expect(dialog).toBeInTheDocument()
    expect(dialog).toHaveClass('post-publish-panel')
    expect(within(dialog).getByLabelText('帖子标题')).toHaveAttribute('maxLength', '40')
    expect(within(dialog).getByLabelText('帖子正文')).toHaveAttribute('maxLength', '1500')
    expect(within(dialog).getByText('0 / 40')).toBeInTheDocument()
    expect(within(dialog).getByText('0 / 1500')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: '发布' })).toBeDisabled()

    await user.type(within(dialog).getByLabelText('帖子标题'), '西区今晚自习室')
    await user.type(within(dialog).getByLabelText('帖子正文'), '想找一个今晚能讨论项目的空教室。')

    expect(within(dialog).getByText('7 / 40')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: '发布' })).toBeEnabled()
  })

  it('发布帖子成功后把新帖插入列表顶部并关闭子界面', async () => {
    useFixedUserId()
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-old',
            title: '旧帖子',
            board: 'dorm',
            reco_score: 0.9,
            reason: null,
            content: '旧内容',
            author_name: '宿舍互助员',
            author_user_id: null,
            like_count: 3,
            comment_count: 1,
            collect_count: 0,
            liked_by_me: false,
            collected_by_me: false,
          },
        ],
      },
      'POST /posts': {
        post_id: 'post-new',
        board: 'library',
        title: '西区今晚自习室',
        content: '想找一个今晚能讨论项目的空教室。',
        author_name: 'frontend-demo-user',
        author_user_id: 'frontend-demo-user',
        created_at: '2026-05-24T20:00:00+08:00',
        like_count: 0,
        comment_count: 0,
        collect_count: 0,
        liked_by_me: false,
        collected_by_me: false,
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    expect(await screen.findByText('旧帖子')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '发布提问' }))
    const dialog = screen.getByRole('dialog', { name: '发布提问' })
    await user.click(within(dialog).getByRole('radio', { name: '图书馆' }))
    await user.type(within(dialog).getByLabelText('帖子标题'), '西区今晚自习室')
    await user.type(within(dialog).getByLabelText('帖子正文'), '想找一个今晚能讨论项目的空教室。')
    await user.click(within(dialog).getByRole('button', { name: '发布' }))

    expect(await screen.findByText('西区今晚自习室')).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: '发布提问' })).not.toBeInTheDocument()
    const titles = screen.getAllByRole('heading', { level: 2 }).map((node) => node.textContent)
    expect(titles.indexOf('西区今晚自习室')).toBeLessThan(titles.indexOf('旧帖子'))
    expect(
      fetchMock.mock.calls.some(([url, init]) => {
        const requestInit = init as RequestInit | undefined
        return (
          requestUrl(url as string | URL | Request).endsWith('/posts?user_id=frontend-demo-user') &&
          requestInit?.method === 'POST' &&
          typeof requestInit.body === 'string' &&
          requestInit.body.includes('"board":"library"')
        )
      }),
    ).toBe(true)
  })

  it('帖子正文样式保留用户发布时输入的换行', () => {
    const summaryBlock = findCssRuleBlocks('.post-summary').find((block) =>
      block.includes('line-height: 1.8'),
    )

    expect(summaryBlock).toBeDefined()
    if (!summaryBlock) {
      throw new Error('帖子正文缺少基础样式。')
    }
    expect(summaryBlock).toContain('white-space: pre-wrap')
  })

  it('只有自己发布的帖子显示删除入口，确认后从列表移除', async () => {
    useFixedUserId()
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-mine',
              title: '我发布的帖子',
              board: 'general',
              reco_score: 0.9,
              reason: null,
              content: '我的内容',
              author_name: 'frontend-demo-user',
              author_user_id: 'frontend-demo-user',
              like_count: 0,
              comment_count: 0,
              liked_by_me: false,
            },
            {
              post_id: 'post-other',
              title: '别人发布的帖子',
              board: 'service',
              reco_score: 0.8,
              reason: null,
              content: '别人的内容',
              author_name: '校园同学',
              author_user_id: 'other-user',
              like_count: 2,
              comment_count: 1,
              liked_by_me: false,
            },
          ],
        },
        'DELETE /posts/post-mine': { body: null, status: 204 },
        'POST /posts/events': { accepted_count: 2 },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    const mine = await screen.findByLabelText('帖子：我发布的帖子')
    const other = screen.getByLabelText('帖子：别人发布的帖子')
    expect(within(mine).getByText('我发布的')).toBeInTheDocument()
    expect(within(mine).getByRole('button', { name: '更多操作：我发布的帖子' })).toBeInTheDocument()
    expect(within(other).queryByRole('button', { name: '更多操作：别人发布的帖子' })).not.toBeInTheDocument()

    await user.click(within(mine).getByRole('button', { name: '更多操作：我发布的帖子' }))
    await user.click(screen.getByRole('menuitem', { name: '删除这条帖子' }))
    const confirmDialog = screen.getByRole('dialog', { name: '确认删除帖子' })
    await user.click(within(confirmDialog).getByRole('button', { name: '确认删除' }))

    await waitFor(() => {
      expect(screen.queryByText('我发布的帖子')).not.toBeInTheDocument()
    })
    expect(screen.getByText('别人发布的帖子')).toBeInTheDocument()
  })

  it('推荐项缺少发布时间时不显示发布时间占位', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-without-date',
              title: '没有发布时间的帖子',
              board: 'service',
              reco_score: 0.8,
              reason: null,
              content: '帖子内容',
              author_name: '校园观察员',
              like_count: 0,
              comment_count: 0,
              liked_by_me: false,
              created_at: null,
            },
          ],
        },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('没有发布时间的帖子')).toBeInTheDocument()
    expect(screen.queryByText('发布时间未知')).not.toBeInTheDocument()
    expect(screen.queryByText('Invalid Date')).not.toBeInTheDocument()
  })

  it('推荐加载成功后批量上报曝光埋点', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-1',
            title: '第一条推荐',
            board: 'library',
            reco_score: 0.9,
            reason: '近期热门',
            content: '推荐内容',
          },
          {
            post_id: 'post-2',
            title: '第二条推荐',
            board: 'dorm',
            reco_score: 0.8,
            reason: '最新发布',
            content: '另一条内容',
          },
        ],
      },
      'POST /posts/events': { accepted_count: 2 },
    })
    vi.stubGlobal('fetch', fetchMock)

    renderPostsPage()

    await screen.findByText('第一条推荐')
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([url, init]) => {
          const requestInit = init as RequestInit | undefined
          return (
            requestUrl(url as string | URL | Request).includes('/posts/events?user_id=') &&
            requestInit?.method === 'POST' &&
            typeof requestInit.body === 'string' &&
            requestInit.body.includes('"event_type":"impression"')
          )
        }),
      ).toBe(true)
    })
  })

  it('推荐列表为空时显示推荐空状态', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('暂无推荐帖子')).toBeInTheDocument()
  })

  it('推荐接口失败时仍显示推荐关注占位', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          body: { detail: '推荐服务尚未接入真实数据，请稍后再试。' },
          ok: false,
          status: 503,
        },
      }),
    )

    renderPostsPage()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '推荐服务尚未接入真实数据，请稍后再试。',
    )
    expect(screen.queryByText('当前为演示推荐数据')).not.toBeInTheDocument()
    expect(screen.queryByText('校园跑腿和打印材料怎么更省时间？')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '推荐关注' })).toBeInTheDocument()
    expect(screen.getByText('即将上线')).toBeInTheDocument()
    expect(screen.getByText('推荐关注功能暂未开放。')).toBeInTheDocument()
  })

  it('展示推荐关注静态占位且不请求热搜接口', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)

    renderPostsPage()

    expect(screen.getByRole('heading', { name: '推荐关注' })).toBeInTheDocument()
    expect(screen.getByText('即将上线')).toBeInTheDocument()
    expect(screen.getByText('推荐关注功能暂未开放。')).toBeInTheDocument()
    expect(await screen.findByText('暂无推荐帖子')).toBeInTheDocument()
    expect(screen.queryByText('热搜加载中...')).not.toBeInTheDocument()
    expect(screen.queryByText('热搜排行榜')).not.toBeInTheDocument()

    const urls = fetchMock.mock.calls.map(([input]) => requestUrl(input as string | URL | Request))
    expect(urls).toHaveLength(1)
    expect(urls[0]).toContain('/reco/recommendations')
    expect(urls.some((url) => url.includes('/qa/hot-questions'))).toBe(false)
  })

  it('标题只展示文本且不再提供详情页链接', async () => {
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
              content: '完整内容',
              author_name: '图书馆向导',
              like_count: 10,
              comment_count: 2,
              liked_by_me: false,
            },
          ],
        },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('图书馆借阅区晚上几点关门？')).toBeInTheDocument()
    expect(
      screen.queryByRole('link', { name: '图书馆借阅区晚上几点关门？' }),
    ).not.toBeInTheDocument()
  })

  it('点击阅读全文后保持统一操作栏，点击收起恢复预览', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-long',
            title: '长内容帖子',
            board: 'service',
            reco_score: 0.9,
            reason: null,
            content:
              '这是一段很长的帖子内容，用来验证首页两行折叠。前半段应该先显示，后半段需要在点击阅读全文之后才展示出来，避免信息流卡片过高。',
            author_name: '校园观察员',
            like_count: 5,
            comment_count: 1,
            liked_by_me: false,
          },
        ],
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    expect(await screen.findByRole('button', { name: /阅读全文/ })).toBeInTheDocument()
    expect(screen.queryByText(/避免信息流卡片过高/)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /阅读全文/ }))

    expect(screen.getByText(/避免信息流卡片过高/)).toBeInTheDocument()
    expect(screen.getByLabelText('帖子操作：长内容帖子')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '收起' })).toBeInTheDocument()
    expect(screen.queryByLabelText('当前路径')).not.toBeInTheDocument()
    await waitFor(() => {
      expect(hasPostEventCall(fetchMock, { postId: 'post-long', eventType: 'read' })).toBe(
        true,
      )
    })

    await user.click(screen.getByRole('button', { name: '收起' }))

    expect(screen.queryByText(/避免信息流卡片过高/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /阅读全文/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '收起' })).not.toBeInTheDocument()
    expect(screen.getByLabelText('帖子操作：长内容帖子')).toBeInTheDocument()
  })

  it('统一操作栏复用点赞和评论交互', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-expanded-actions',
              title: '展开操作帖子',
              board: 'dorm',
              reco_score: 0.9,
              reason: null,
              content:
                '这是一段用于展开操作框测试的长内容，前半段在首页展示，点击阅读全文之后展示完整内容，并允许用户继续点赞评论，继续验证底部操作框不会丢失原有交互能力。',
              author_name: '宿舍互助员',
              like_count: 4,
              comment_count: 1,
              liked_by_me: false,
            },
          ],
        },
        'POST /posts/post-expanded-actions/like': {
          post_id: 'post-expanded-actions',
          like_count: 5,
          comment_count: 1,
          liked_by_me: true,
        },
        '/posts/post-expanded-actions/comments': {
          post_id: 'post-expanded-actions',
          sort: 'default',
          items: [],
        },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: /阅读全文/ }))
    const expandedActions = screen.getByLabelText('帖子操作：展开操作帖子')

    await user.click(within(expandedActions).getByRole('button', { name: '♡ 4' }))
    expect(await within(expandedActions).findByRole('button', { name: '♥ 5' })).toBeInTheDocument()

    await user.click(within(expandedActions).getByRole('button', { name: '💬 1' }))

    expect(await screen.findByLabelText('评论区：展开操作帖子')).toBeInTheDocument()
  })

  it('阅读全文前后使用同一套评论居中的非吸附底部操作栏样式', () => {
    const css = readCss()
    const actionBlocks = findCssRuleBlocks('.post-actions')
    const baseActionBlock = actionBlocks.find((block) => block.includes('display: grid'))

    expect(css).not.toContain('.post-actions--expanded')
    expect(baseActionBlock).toBeDefined()
    if (!baseActionBlock) {
      throw new Error('帖子操作栏缺少基础样式。')
    }
    expect(baseActionBlock).toContain('border-radius: var(--r-md)')
    expect(baseActionBlock).toContain('border-bottom')
    expect(baseActionBlock).toContain('grid-template-columns: 1fr 1fr 1fr 1fr')
    expect(baseActionBlock).not.toContain('position: sticky')
    expect(css).toContain('.post-action-button--like')
    expect(css).toContain('.post-action-button--collect')
    expect(css).toContain('.post-action-button--comment')
    expect(css).toContain('.post-action-button--share')
    expect(css).toContain('.post-action-button--collapse')
    expect(css).toContain('display: grid')
    expect(css).toContain('grid-column: 1')
    expect(css).toContain('grid-column: 2')
    expect(css).toContain('grid-column: 3')
    expect(css).toContain('grid-column: 4')
    expect(css).toContain('justify-self: center')
    expect(css).toContain('position: absolute')
    expect(css).toContain('.post-action-button--collapse')
    expect(css).not.toContain('.post-action-button--collapse {\n  grid-column: 3')
  })

  it('点击评论在当前卡片内展开评论区并可收起', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-comment',
            title: '评论占位帖子',
            board: 'dorm',
            reco_score: 0.9,
            reason: null,
            content: '帖子内容',
            author_name: '宿舍互助员',
            like_count: 3,
            comment_count: 2,
            liked_by_me: false,
          },
        ],
      },
      '/posts/post-comment/comments': {
        post_id: 'post-comment',
        sort: 'default',
        items: [
          {
            comment_id: 'comment-1',
            post_id: 'post-comment',
            parent_comment_id: null,
            author_name: '林同学',
            content: '晚高峰预约系统偶尔会卡。',
            created_at: '2026-05-23T00:00:00Z',
            like_count: 5,
            liked_by_me: false,
            reply_count: 1,
            replies: [
              {
                comment_id: 'reply-1',
                post_id: 'post-comment',
                parent_comment_id: 'comment-1',
                author_name: '陈同学',
                content: '我也是提前预约才抢到位置。',
                created_at: '2026-05-23T00:01:00Z',
                like_count: 2,
                liked_by_me: false,
                reply_count: 0,
                replies: [],
              },
            ],
          },
        ],
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '💬 2' }))
    expect(await screen.findByLabelText('评论区：评论占位帖子')).toBeInTheDocument()
    await waitFor(() => {
      expect(
        hasPostEventCall(fetchMock, {
          postId: 'post-comment',
          eventType: 'comment_open',
        }),
      ).toBe(true)
    })
    expect(screen.queryByRole('dialog', { name: '评论区' })).not.toBeInTheDocument()
    expect(screen.getByText('林同学')).toBeInTheDocument()
    expect(screen.getByText('晚高峰预约系统偶尔会卡。')).toBeInTheDocument()
    expect(screen.getByText('陈同学')).toBeInTheDocument()
    expect(screen.getByText('我也是提前预约才抢到位置。')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '赞评论，当前 5 个赞' })).toHaveTextContent('♡ 5')
    expect(screen.getByRole('button', { name: '赞评论，当前 2 个赞' })).toHaveTextContent('♡ 2')
    expect(screen.getAllByRole('button', { name: '回复 林同学' })).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: '回复 林同学' })[0]).toHaveTextContent('回复')
    // 验证折叠切换按钮存在（顶级评论有 1 条回复）
    expect(screen.getByRole('button', { name: '折叠 1 条回复' })).toHaveTextContent('💬 1')

    await user.click(screen.getByRole('button', { name: '收起评论' }))
    expect(screen.queryByLabelText('评论区：评论占位帖子')).not.toBeInTheDocument()
  })

  it('发布主评论后更新评论区和帖子评论数', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-new-comment',
              title: '发表评论帖子',
              board: 'dorm',
              reco_score: 0.9,
              reason: null,
              content: '帖子内容',
              author_name: '宿舍互助员',
              like_count: 3,
              comment_count: 2,
              liked_by_me: false,
            },
          ],
        },
        '/posts/post-new-comment/comments': {
          post_id: 'post-new-comment',
          sort: 'default',
          items: [],
        },
        'POST /posts/post-new-comment/comments': {
          comment_id: 'comment-new',
          post_id: 'post-new-comment',
          parent_comment_id: null,
          author_name: 'frontend-demo-user',
          content: '这个提醒很实用。',
          created_at: '2026-05-23T00:00:00Z',
          like_count: 0,
          liked_by_me: false,
          reply_count: 0,
          replies: [],
        },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '💬 2' }))
    await user.type(await screen.findByLabelText('写下你的评论'), '这个提醒很实用。')
    await user.click(screen.getByRole('button', { name: '发表评论' }))

    expect(await screen.findByText('这个提醒很实用。')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '💬 3' })).toBeInTheDocument()
  })

  it('回复评论时使用与主评论一致的评论项样式', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-reply',
              title: '回复帖子',
              board: 'library',
              reco_score: 0.9,
              reason: null,
              content: '帖子内容',
              author_name: '图书馆向导',
              like_count: 0,
              comment_count: 1,
              liked_by_me: false,
            },
          ],
        },
        '/posts/post-reply/comments': {
          post_id: 'post-reply',
          sort: 'default',
          items: [
            {
              comment_id: 'comment-parent',
              post_id: 'post-reply',
              parent_comment_id: null,
              author_name: '林同学',
              content: '主评论内容',
              created_at: '2026-05-23T00:00:00Z',
              like_count: 1,
              liked_by_me: false,
              reply_count: 0,
              replies: [],
            },
          ],
        },
        'POST /posts/post-reply/comments': {
          comment_id: 'reply-new',
          post_id: 'post-reply',
          parent_comment_id: 'comment-parent',
          author_name: 'frontend-demo-user',
          content: '回复内容',
          created_at: '2026-05-23T00:01:00Z',
          like_count: 0,
          liked_by_me: false,
          reply_count: 0,
          replies: [],
        },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '💬 1' }))
    await user.click(await screen.findByRole('button', { name: '回复 林同学' }))
    await user.type(screen.getByLabelText('回复林同学'), '回复内容')
    await user.click(screen.getByRole('button', { name: '发表回复' }))

    const reply = await screen.findByLabelText('回复：frontend-demo-user')
    expect(reply).toHaveTextContent('frontend-demo-user')
    expect(reply).toHaveTextContent('回复 林同学')
    expect(reply).toHaveTextContent('回复内容')
    expect(reply.querySelector('.post-comment-avatar')).not.toBeNull()
    expect(within(reply).getByRole('button', { name: '赞评论，当前 0 个赞' })).toHaveTextContent('♡ 0')
    expect(within(reply).getByRole('button', { name: '回复 林同学' })).toHaveTextContent('回复')
    expect(screen.queryByText('frontend-demo-user：回复内容')).not.toBeInTheDocument()
  })

  it('点击💬按钮折叠和展开回复，回复按钮打开回复表单', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-toggle',
            title: '折叠回复帖子',
            board: 'dorm',
            reco_score: 0.9,
            reason: null,
            content: '帖子内容',
            author_name: '宿舍互助员',
            like_count: 3,
            comment_count: 1,
            liked_by_me: false,
          },
        ],
      },
      '/posts/post-toggle/comments': {
        post_id: 'post-toggle',
        sort: 'default',
        items: [
          {
            comment_id: 'comment-toggle',
            post_id: 'post-toggle',
            parent_comment_id: null,
            author_name: '林同学',
            content: '主评论内容',
            created_at: '2026-05-23T00:00:00Z',
            like_count: 1,
            liked_by_me: false,
            reply_count: 1,
            replies: [
              {
                comment_id: 'reply-toggle',
                post_id: 'post-toggle',
                parent_comment_id: 'comment-toggle',
                author_name: '陈同学',
                content: '这是一条回复',
                created_at: '2026-05-23T00:01:00Z',
                like_count: 0,
                liked_by_me: false,
                reply_count: 0,
                replies: [],
              },
            ],
          },
        ],
      },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    // 展开评论区
    await user.click(await screen.findByRole('button', { name: '💬 1' }))
    await screen.findByLabelText('评论区：折叠回复帖子')

    // 初始状态：回复可见，折叠按钮存在
    expect(screen.getByText('这是一条回复')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '折叠 1 条回复' })).toBeInTheDocument()

    // 点击 💬 切换按钮折叠回复
    await user.click(screen.getByRole('button', { name: '折叠 1 条回复' }))
    expect(screen.queryByText('这是一条回复')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '展开 1 条回复' })).toBeInTheDocument()

    // 再次点击展开回复
    await user.click(screen.getByRole('button', { name: '展开 1 条回复' }))
    expect(screen.getByText('这是一条回复')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '折叠 1 条回复' })).toBeInTheDocument()

    // "回复" 文字按钮打开回复表单（顶级评论和回复各有一个，点击顶级评论的）
    const replyButtons = screen.getAllByRole('button', { name: '回复 林同学' })
    expect(replyButtons).toHaveLength(2)
    await user.click(replyButtons[0])
    expect(screen.getByLabelText('回复林同学')).toBeInTheDocument()
  })

  it('切换评论排序会按最新参数重新加载', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-sort',
            title: '排序帖子',
            board: 'service',
            reco_score: 0.9,
            reason: null,
            content: '帖子内容',
            author_name: '校园观察员',
            like_count: 0,
            comment_count: 1,
            liked_by_me: false,
          },
        ],
      },
      '/posts/post-sort/comments': {
        post_id: 'post-sort',
        sort: 'latest',
        items: [],
      },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '💬 1' }))
    const comments = await screen.findByLabelText('评论区：排序帖子')
    await user.click(within(comments).getByRole('tab', { name: '最新' }))

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          requestUrl(input as string | URL | Request).includes('sort=latest'),
        ),
      ).toBe(true)
    })
  })

  it('点击评论点赞更新评论点赞状态', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-comment-like',
              title: '评论点赞帖子',
              board: 'dorm',
              reco_score: 0.9,
              reason: null,
              content: '帖子内容',
              author_name: '宿舍互助员',
              like_count: 0,
              comment_count: 1,
              liked_by_me: false,
            },
          ],
        },
        '/posts/post-comment-like/comments': {
          post_id: 'post-comment-like',
          sort: 'default',
          items: [
            {
              comment_id: 'comment-like',
              post_id: 'post-comment-like',
              parent_comment_id: null,
              author_name: '林同学',
              content: '可点赞评论',
              created_at: '2026-05-23T00:00:00Z',
              like_count: 1,
              liked_by_me: false,
              reply_count: 0,
              replies: [],
            },
          ],
        },
        'POST /posts/post-comment-like/comments/comment-like/like': {
          comment_id: 'comment-like',
          post_id: 'post-comment-like',
          like_count: 2,
          liked_by_me: true,
        },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '💬 1' }))
    await user.click(await screen.findByRole('button', { name: '赞评论，当前 1 个赞' }))

    expect(await screen.findByRole('button', { name: '取消赞评论，当前 2 个赞' })).toHaveTextContent(
      '♥ 2',
    )
  })

  it('发布提问打开可填写的非全屏子界面', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(screen.getByRole('button', { name: '发布提问' }))
    const dialog = screen.getByRole('dialog', { name: '发布提问' })
    expect(dialog).toHaveClass('post-publish-panel')
    expect(within(dialog).getByLabelText('帖子标题')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('帖子正文')).toBeInTheDocument()
  })

  it('点击点赞和再次点击会调用后端并更新数字', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-like',
            title: '点赞帖子',
            board: 'dorm',
            reco_score: 0.9,
            reason: null,
            content: '帖子内容',
            author_name: '宿舍互助员',
            like_count: 7,
            comment_count: 0,
            liked_by_me: false,
          },
        ],
      },
      'POST /posts/post-like/like': {
        post_id: 'post-like',
        like_count: 8,
        comment_count: 0,
        liked_by_me: true,
      },
      'DELETE /posts/post-like/like': {
        post_id: 'post-like',
        like_count: 7,
        comment_count: 0,
        liked_by_me: false,
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '♡ 7' }))
    expect(await screen.findByRole('button', { name: '♥ 8' })).toBeInTheDocument()
    await waitFor(() => {
      expect(hasPostEventCall(fetchMock, { postId: 'post-like', eventType: 'like' })).toBe(
        true,
      )
    })

    await user.click(screen.getByRole('button', { name: '♥ 8' }))
    expect(await screen.findByRole('button', { name: '♡ 7' })).toBeInTheDocument()
  })

  it('点击收藏按钮切换收藏状态并更新计数', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-collect',
            title: '收藏帖子',
            board: 'dorm',
            reco_score: 0.9,
            reason: null,
            content: '帖子内容',
            author_name: '宿舍互助员',
            like_count: 0,
            comment_count: 0,
            collect_count: 3,
            liked_by_me: false,
            collected_by_me: false,
          },
        ],
      },
      'POST /collect/post-collect': {
        ok: true,
        collect_count: 4,
        collected_by_me: true,
      },
      'DELETE /collect/post-collect': {
        ok: true,
        collect_count: 3,
        collected_by_me: false,
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    // 初始状态：未收藏，显示 ☆ 3
    await user.click(await screen.findByRole('button', { name: '☆ 3' }))
    // 收藏后：显示 ★ 4
    expect(await screen.findByRole('button', { name: '★ 4' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '★ 4' }))
    // 取消收藏：显示 ☆ 3
    expect(await screen.findByRole('button', { name: '☆ 3' })).toBeInTheDocument()
  })

  it('点击转发复制帖子列表链接', async () => {
    const writeText = vi
      .spyOn(clipboard, 'copyTextToClipboard')
      .mockResolvedValue(undefined)
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': {
          items: [
            {
              post_id: 'post-share',
              title: '转发帖子',
              board: 'service',
              reco_score: 0.9,
              reason: null,
              content: '帖子内容',
              author_name: '校园观察员',
              like_count: 0,
              comment_count: 0,
              liked_by_me: false,
            },
          ],
        },
      }),
    )

    renderPostsPage()

    const shareButton = await screen.findByRole('button', { name: '转发' })

    vi.useFakeTimers()
    await act(async () => {
      fireEvent.click(shareButton)
      await Promise.resolve()
    })

    expect(writeText).toHaveBeenCalledWith('http://localhost:3000/posts')
    expect(screen.getByRole('status')).toHaveTextContent('✓ 链接复制成功！')
    expect(screen.getByRole('button', { name: '转发' })).toHaveTextContent('↗')

    act(() => {
      vi.advanceTimersByTime(3000)
    })

    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('点击最新 tab 后请求按发布时间排序的信息流', async () => {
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
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-latest',
            title: '最新发布的帖子',
            board: 'service',
            reco_score: 0,
            reason: '最新发布',
            content: '刚刚发布的校园提醒。',
            author_name: '校园观察员',
            like_count: 1,
            comment_count: 0,
            liked_by_me: false,
            created_at: '2026-05-24T00:00:00Z',
          },
        ],
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await screen.findByText('最新发布的帖子')
    await user.click(screen.getByRole('tab', { name: '最新' }))
    await screen.findByText('最新发布的帖子')

    const urls = fetchMock.mock.calls.map(([url]) => String(url))
    expect(screen.getByRole('tab', { name: '最新' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    expect(urls.some((url) => url.includes('sort=latest'))).toBe(true)
  })

  it('点击热门 tab 后请求按热度排序的信息流', async () => {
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
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-hot',
            title: '热门互动的帖子',
            board: 'service',
            reco_score: 128,
            reason: '热门互动',
            content: '点赞、阅读和评论都很多的校园提醒。',
            author_name: '校园观察员',
            like_count: 20,
            comment_count: 12,
            liked_by_me: false,
            created_at: '2026-05-24T00:00:00Z',
          },
        ],
      },
      'POST /posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await screen.findByText('热门互动的帖子')
    const tabs = screen.getAllByRole('tab').map((tab) => tab.textContent)
    expect(tabs).toEqual(['推荐', '热门', '最新'])

    await user.click(screen.getByRole('tab', { name: '热门' }))
    await screen.findByText('热门互动的帖子')

    const urls = fetchMock.mock.calls.map(([url]) => String(url))
    expect(screen.getByRole('tab', { name: '热门' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    expect(urls.some((url) => url.includes('sort=hot'))).toBe(true)
  })

  it('热门 tab 禁用已消费调试开关且请求不带过滤调试参数', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await screen.findByText('暂无推荐帖子')
    await user.click(screen.getByRole('tab', { name: '热门' }))
    await screen.findByText('暂无热门帖子')

    expect(screen.getByRole('switch', { name: '显示已读/互动过的帖子' })).toBeDisabled()
    await waitFor(() => {
      const hotUrls = fetchMock.mock.calls
        .map(([url]) => String(url))
        .filter((url) => url.includes('sort=hot'))
      expect(hotUrls.length).toBeGreaterThan(0)
      expect(hotUrls.every((url) => !url.includes('disable_consumed_filter=true'))).toBe(
        true,
      )
    })
  })

  it('从最新 tab 切回推荐 tab 后重新请求推荐排序', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await screen.findByText('暂无推荐帖子')
    await user.click(screen.getByRole('tab', { name: '最新' }))
    await user.click(screen.getByRole('tab', { name: '推荐' }))

    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => String(url))
      expect(urls.some((url) => url.includes('sort=latest'))).toBe(true)
      expect(urls.filter((url) => url.includes('sort=recommended'))).toHaveLength(2)
    })
  })

  it('从热门 tab 切回推荐 tab 后重新请求推荐排序', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await screen.findByText('暂无推荐帖子')
    await user.click(screen.getByRole('tab', { name: '热门' }))
    await user.click(screen.getByRole('tab', { name: '推荐' }))

    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => String(url))
      expect(urls.some((url) => url.includes('sort=hot'))).toBe(true)
      expect(urls.filter((url) => url.includes('sort=recommended'))).toHaveLength(2)
    })
  })

  it('默认显示已读/互动过的帖子并在推荐请求带上调试参数', async () => {
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)

    renderPostsPage()

    await screen.findByText('暂无推荐帖子')
    expect(screen.getByRole('switch', { name: '显示已读/互动过的帖子' })).toHaveAttribute(
      'aria-checked',
      'true',
    )

    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => String(url))
      expect(
        urls.some((url) => url.includes('disable_consumed_filter=true')),
      ).toBe(true)
    })
  })

  it('带 highlight 查询参数时切到最新流并高亮目标帖', async () => {
    useFixedUserId()
    Element.prototype.scrollIntoView = vi.fn()
    const fetchMock = fakeFetchByPath({
      '/reco/recommendations': {
        items: [
          {
            post_id: 'post-hl',
            title: '今年体测是什么时间',
            board: 'general',
            reco_score: 0,
            reason: '最新发布',
            content: '在博学小鲤没查到，求知道的同学解答～',
            author_name: '我',
            author_user_id: 'frontend-demo-user',
            like_count: 0,
            comment_count: 0,
            liked_by_me: false,
            created_at: '2026-05-25T00:00:00Z',
          },
        ],
      },
      '/posts/events': { accepted_count: 1 },
    })
    vi.stubGlobal('fetch', fetchMock)

    render(
      <MemoryRouter initialEntries={['/posts?highlight=post-hl']}>
        <Routes>
          <Route path="/posts" element={<PostsPage />} />
        </Routes>
      </MemoryRouter>,
    )

    const article = await screen.findByRole('article', {
      name: '帖子：今年体测是什么时间',
    })
    expect(article).toHaveClass('post-card--highlight')
    expect(screen.getByRole('tab', { name: '最新' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => String(url))
      expect(urls.some((url) => url.includes('sort=latest'))).toBe(true)
    })
  })
})
