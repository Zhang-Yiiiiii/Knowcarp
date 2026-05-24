import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  createPostComment,
  fetchPostComments,
  setPostCommentLiked,
  setPostLiked,
  trackPostEvents,
} from './postsApi'

function fakeFetch(body: unknown, init: { ok?: boolean; status?: number } = {}) {
  return vi.fn().mockResolvedValue({
    ok: init.ok ?? true,
    status: init.status ?? 200,
    json: async () => body,
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('postsApi', () => {
  it('点赞和取消点赞使用对应 HTTP 方法', async () => {
    const fetchMock = fakeFetch({
      post_id: 'post-1',
      like_count: 4,
      comment_count: 2,
      liked_by_me: true,
    })
    vi.stubGlobal('fetch', fetchMock)

    await setPostLiked('http://api.test', 'post-1', 'web-1', true)
    await setPostLiked('http://api.test', 'post-1', 'web-1', false)

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/posts/post-1/like?user_id=web-1',
    )
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('POST')
    expect((fetchMock.mock.calls[1][1] as RequestInit).method).toBe('DELETE')
  })

  it('读取评论列表时携带 user_id 和排序参数', async () => {
    const fetchMock = fakeFetch({
      post_id: 'post-1',
      sort: 'latest',
      items: [],
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await fetchPostComments('http://api.test/', 'post-1', {
      userId: 'web-1',
      sort: 'latest',
    })

    expect(result.sort).toBe('latest')
    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/posts/post-1/comments?user_id=web-1&sort=latest',
    )
  })

  it('发表评论和回复时发送正文与父评论 ID', async () => {
    const fetchMock = fakeFetch({
      comment_id: 'comment-1',
      post_id: 'post-1',
      parent_comment_id: 'parent-1',
      author_name: 'web-1',
      content: '回复内容',
      created_at: '2026-05-23T00:00:00Z',
      like_count: 0,
      liked_by_me: false,
      reply_count: 0,
      replies: [],
    })
    vi.stubGlobal('fetch', fetchMock)

    await createPostComment('http://api.test', 'post-1', 'web-1', {
      content: '回复内容',
      parentCommentId: 'parent-1',
    })

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/posts/post-1/comments?user_id=web-1',
    )
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('POST')
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBe(
      JSON.stringify({ content: '回复内容', parent_comment_id: 'parent-1' }),
    )
  })

  it('评论点赞和取消点赞使用对应 HTTP 方法', async () => {
    const fetchMock = fakeFetch({
      comment_id: 'comment-1',
      post_id: 'post-1',
      like_count: 2,
      liked_by_me: true,
    })
    vi.stubGlobal('fetch', fetchMock)

    await setPostCommentLiked('http://api.test', 'post-1', 'comment-1', 'web-1', true)
    await setPostCommentLiked('http://api.test', 'post-1', 'comment-1', 'web-1', false)

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/posts/post-1/comments/comment-1/like?user_id=web-1',
    )
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('POST')
    expect((fetchMock.mock.calls[1][1] as RequestInit).method).toBe('DELETE')
  })

  it('批量上报帖子行为埋点', async () => {
    const fetchMock = fakeFetch({ accepted_count: 2 })
    vi.stubGlobal('fetch', fetchMock)

    const result = await trackPostEvents('http://api.test/', 'web-1', [
      { postId: 'post-1', eventType: 'impression', scene: 'feed' },
      { postId: 'post-1', eventType: 'read', scene: 'feed', dwellMs: 1200 },
    ])

    expect(result.accepted_count).toBe(2)
    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/posts/events?user_id=web-1',
    )
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('POST')
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBe(
      JSON.stringify({
        events: [
          {
            post_id: 'post-1',
            event_type: 'impression',
            scene: 'feed',
            dwell_ms: null,
          },
          {
            post_id: 'post-1',
            event_type: 'read',
            scene: 'feed',
            dwell_ms: 1200,
          },
        ],
      }),
    )
  })
})
