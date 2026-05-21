import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchHealth, sendMessage } from './chatApi'
import { ApiError } from './client'

interface FakeResponseInit {
  ok?: boolean
  status?: number
}

function fakeFetch(body: unknown, init: FakeResponseInit = {}) {
  return vi.fn().mockResolvedValue({
    ok: init.ok ?? true,
    status: init.status ?? 200,
    json: async () => body,
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('sendMessage', () => {
  it('按 API 契约组装请求并解析响应', async () => {
    const fetchMock = fakeFetch({
      conversation_id: 'conv-1',
      message: {
        message_id: 'a-1',
        role: 'assistant',
        content: '图书馆借阅区开放到 22:00。',
        created_at: '2026-05-21T00:00:00Z',
        parent_message_id: 'u-1',
      },
      mode: 'rag+llm',
      knowledge_base_id: 'campus_knowledge',
      sources: [],
      finish_reason: 'stop',
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await sendMessage({
      baseUrl: 'http://api.test',
      content: '图书馆几点关门？',
      conversationId: 'conv-1',
      userId: 'web-1',
      messageId: 'u-1',
    })

    expect(result.conversation_id).toBe('conv-1')
    expect(result.message.content).toBe('图书馆借阅区开放到 22:00。')

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('http://api.test/chat/messages')
    expect(init.method).toBe('POST')
    const payload = JSON.parse(init.body as string)
    expect(payload.conversation_id).toBe('conv-1')
    expect(payload.user_id).toBe('web-1')
    expect(payload.message).toEqual({
      message_id: 'u-1',
      role: 'user',
      content: '图书馆几点关门？',
    })
    expect(payload.stream).toBe(false)
  })

  it('后端返回错误时抛出带 detail 的 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch({ detail: '请求参数不合法' }, { ok: false, status: 400 }),
    )

    await expect(
      sendMessage({ baseUrl: 'http://api.test', content: '问题' }),
    ).rejects.toMatchObject({ status: 400, message: '请求参数不合法' })
  })

  it('网络异常时抛出 status 为 0 的 ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')))

    const error = await sendMessage({
      baseUrl: 'http://api.test',
      content: '问题',
    }).catch((err: unknown) => err)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(0)
  })

  it('成功响应体无法解析为 JSON 时抛出 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => {
          throw new SyntaxError('Unexpected end of JSON input')
        },
      }),
    )

    await expect(
      sendMessage({ baseUrl: 'http://api.test', content: '问题' }),
    ).rejects.toBeInstanceOf(ApiError)
  })
})

describe('fetchHealth', () => {
  it('请求 /health 并返回健康状态', async () => {
    const fetchMock = fakeFetch({ status: 'ok', environment: 'development' })
    vi.stubGlobal('fetch', fetchMock)

    const health = await fetchHealth('http://api.test')

    expect(health.status).toBe('ok')
    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/health')
  })
})
