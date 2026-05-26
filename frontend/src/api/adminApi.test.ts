import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchPostReviewLogs, runPostReview } from './adminApi'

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

describe('adminApi post-review', () => {
  it('runPostReview 向 /admin/post-review/run 发 POST 并返回统计', async () => {
    const fetchMock = fakeFetch({ scanned: 3, reviewed: 2, valuable: 1 })
    vi.stubGlobal('fetch', fetchMock)

    const result = await runPostReview('http://api.test')

    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/admin/post-review/run')
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('POST')
    expect(result).toEqual({ scanned: 3, reviewed: 2, valuable: 1 })
  })

  it('fetchPostReviewLogs 带分页参数 GET 审核记录', async () => {
    const fetchMock = fakeFetch({ items: [], total: 0, page: 2, page_size: 5 })
    vi.stubGlobal('fetch', fetchMock)

    await fetchPostReviewLogs('http://api.test', 2, 5)

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/admin/post-review/logs?page=2&page_size=5',
    )
  })
})
