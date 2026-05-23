import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { SETTINGS_STORAGE_KEY, resetSettingsStore } from '../features/settings/settingsStore'
import { PostsPage } from './PostsPage'
import * as clipboard from '../utils/clipboard'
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
    expect(screen.getByText(/宿舍水电问题优先通过后勤报修入口提交/)).toBeInTheDocument()
    expect(screen.queryByText(/\d+(\.\d+)?k? 浏览/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '♡ 73' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '💬 12' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '转发' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '转发' })).toHaveTextContent('↗')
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

  it('推荐接口失败时显示错误提示，热搜仍正常渲染', async () => {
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

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '推荐服务尚未接入真实数据，请稍后再试。',
    )
    expect(screen.queryByText('当前为演示推荐数据')).not.toBeInTheDocument()
    expect(screen.queryByText('校园跑腿和打印材料怎么更省时间？')).not.toBeInTheDocument()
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
        '/qa/hot-questions': { items: [] },
      }),
    )

    renderPostsPage()

    expect(await screen.findByText('图书馆借阅区晚上几点关门？')).toBeInTheDocument()
    expect(
      screen.queryByRole('link', { name: '图书馆借阅区晚上几点关门？' }),
    ).not.toBeInTheDocument()
  })

  it('点击阅读全文后显示底部操作框，点击收起恢复预览', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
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
        '/qa/hot-questions': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    expect(await screen.findByRole('button', { name: /阅读全文/ })).toBeInTheDocument()
    expect(screen.queryByText(/避免信息流卡片过高/)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /阅读全文/ }))

    expect(screen.getByText(/避免信息流卡片过高/)).toBeInTheDocument()
    expect(screen.getByLabelText('全文阅读操作：长内容帖子')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '收起' })).toBeInTheDocument()
    expect(screen.queryByLabelText('当前路径')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '收起' }))

    expect(screen.queryByText(/避免信息流卡片过高/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /阅读全文/ })).toBeInTheDocument()
    expect(screen.queryByLabelText('全文阅读操作：长内容帖子')).not.toBeInTheDocument()
  })

  it('全文阅读底部操作框复用点赞和评论交互', async () => {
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
        '/qa/hot-questions': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: /阅读全文/ }))
    const expandedActions = screen.getByLabelText('全文阅读操作：展开操作帖子')

    await user.click(within(expandedActions).getByRole('button', { name: '♡ 4' }))
    expect(await within(expandedActions).findByRole('button', { name: '♥ 5' })).toBeInTheDocument()

    await user.click(within(expandedActions).getByRole('button', { name: '💬 1' }))

    expect(await screen.findByLabelText('评论区：展开操作帖子')).toBeInTheDocument()
  })

  it('点击评论在当前卡片内展开评论区并可收起', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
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
        '/qa/hot-questions': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '💬 2' }))
    expect(await screen.findByLabelText('评论区：评论占位帖子')).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: '评论区' })).not.toBeInTheDocument()
    expect(screen.getByText('林同学')).toBeInTheDocument()
    expect(screen.getByText('晚高峰预约系统偶尔会卡。')).toBeInTheDocument()
    expect(screen.getByText('陈同学')).toBeInTheDocument()
    expect(screen.getByText('我也是提前预约才抢到位置。')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '赞评论，当前 5 个赞' })).toHaveTextContent('♡ 5')
    expect(screen.getByRole('button', { name: '赞评论，当前 2 个赞' })).toHaveTextContent('♡ 2')
    expect(screen.getAllByRole('button', { name: '回复 林同学' })).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: '回复 林同学' })[0]).toHaveTextContent('💬 林同学')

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
        '/qa/hot-questions': { items: [] },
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
        '/qa/hot-questions': { items: [] },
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
    expect(within(reply).getByRole('button', { name: '回复 林同学' })).toHaveTextContent('💬 林同学')
    expect(screen.queryByText('frontend-demo-user：回复内容')).not.toBeInTheDocument()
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
      '/qa/hot-questions': { items: [] },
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
        '/qa/hot-questions': { items: [] },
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

  it('发布提问仍打开占位弹窗', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetchByPath({
        '/reco/recommendations': { items: [] },
        '/qa/hot-questions': { items: [] },
      }),
    )
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(screen.getByRole('button', { name: '发布提问' }))
    expect(screen.getByRole('dialog', { name: '发布提问' })).toHaveTextContent(
      '发布功能暂未开放',
    )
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
      '/qa/hot-questions': { items: [] },
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    renderPostsPage()

    await user.click(await screen.findByRole('button', { name: '♡ 7' }))
    expect(await screen.findByRole('button', { name: '♥ 8' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '♥ 8' }))
    expect(await screen.findByRole('button', { name: '♡ 7' })).toBeInTheDocument()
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
        '/qa/hot-questions': { items: [] },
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
