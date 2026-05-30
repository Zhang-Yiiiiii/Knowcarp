import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  fetchHealth,
  fetchHotQuestions,
  fetchRecommendations,
  sendMessage,
  sendMessageStream,
  uploadAttachments,
} from './chatApi'
import { ApiError } from './client'
import type { ChatStreamEvent } from './types'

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

function createTextStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()

  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk))
      }
      controller.close()
    },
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

  it('携带附件时附加 attachment_id 引用', async () => {
    const fetchMock = fakeFetch({
      conversation_id: 'conv-1',
      message: {
        message_id: 'a-1',
        role: 'assistant',
        content: '我已阅读附件。',
        created_at: '2026-05-21T00:00:00Z',
        parent_message_id: 'u-1',
      },
      mode: 'rag+llm',
      knowledge_base_id: 'campus_knowledge',
      sources: [],
      finish_reason: 'stop',
    })
    vi.stubGlobal('fetch', fetchMock)

    await sendMessage({
      baseUrl: 'http://api.test',
      content: '请阅读附件',
      attachmentIds: ['att-1', 'att-2'],
    })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const payload = JSON.parse(init.body as string)
    expect(payload.message.attachments).toEqual([
      { attachment_id: 'att-1' },
      { attachment_id: 'att-2' },
    ])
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

describe('sendMessageStream', () => {
  it('按 SSE 事件顺序解析流式聊天响应', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      body: createTextStream([
        'event: conversation.started\n',
        'data: {"conversation_id":"conv-1","user_message_id":"u-1",',
        '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
        'event: message.delta\n',
        'data: {"conversation_id":"conv-1","message_id":"a-1",',
        '"delta":"图书馆借阅区"}\n\n',
        'event: message.delta\n',
        'data: {"conversation_id":"conv-1","message_id":"a-1",',
        '"delta":"开放到 22:00。"}\n\n',
        'event: message.completed\n',
        'data: {"conversation_id":"conv-1","message":{"message_id":"a-1",',
        '"role":"assistant","content":"图书馆借阅区开放到 22:00。",',
        '"created_at":"2026-05-21T00:00:00Z","parent_message_id":"u-1"},',
        '"mode":"rag+llm","knowledge_base_id":"campus_knowledge",',
        '"sources":[],"finish_reason":"stop"}\n\n',
      ]),
    })
    vi.stubGlobal('fetch', fetchMock)

    const events: string[] = []

    await sendMessageStream({
      baseUrl: 'http://api.test',
      content: '图书馆几点关门？',
      conversationId: 'conv-1',
      userId: 'web-1',
      messageId: 'u-1',
      onEvent: (event) => {
        events.push(event.event)
      },
    })

    expect(events).toEqual([
      'conversation.started',
      'message.delta',
      'message.delta',
      'message.completed',
    ])

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('http://api.test/chat/messages/stream')
    expect(init.method).toBe('POST')
    const payload = JSON.parse(init.body as string)
    expect(payload.stream).toBe(true)
  })

  it('能解析状态事件并保留阶段标签', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        body: createTextStream([
          'event: conversation.started\n',
          'data: {"conversation_id":"conv-1","user_message_id":"u-1",',
          '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
          'event: message.status\n',
          'data: {"conversation_id":"conv-1","message_id":"a-1",',
          '"phase":"tool_calling","label":"正在调用工具 · retrieve_campus_knowledge",',
          '"tool_name":"retrieve_campus_knowledge"}\n\n',
          'event: message.completed\n',
          'data: {"conversation_id":"conv-1","message":{"message_id":"a-1",',
          '"role":"assistant","content":"完成","created_at":"2026-05-21T00:00:00Z",',
          '"parent_message_id":"u-1"},"mode":"rag+llm",',
          '"knowledge_base_id":"campus_knowledge","sources":[],"finish_reason":"stop"}\n\n',
        ]),
      }),
    )

    const events: ChatStreamEvent[] = []

    await sendMessageStream({
      baseUrl: 'http://api.test',
      content: '问题',
      onEvent: (event) => {
        events.push(event)
      },
    })

    expect(events[1]).toMatchObject({
      event: 'message.status',
      data: {
        phase: 'tool_calling',
        label: '正在调用工具 · retrieve_campus_knowledge',
        tool_name: 'retrieve_campus_knowledge',
      },
    })
  })

  it('收到 error 事件时抛出 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        body: createTextStream([
          'event: error\n',
          'data: {"detail":"流式生成失败"}\n\n',
        ]),
      }),
    )

    const events: string[] = []

    await expect(
      sendMessageStream({
        baseUrl: 'http://api.test',
        content: '问题',
        onEvent: (event) => {
          events.push(event.event)
        },
      }),
    ).rejects.toMatchObject({ status: 0, message: '流式生成失败' })

    expect(events).toEqual(['error'])
  })
})

describe('uploadAttachments', () => {
  it('使用 FormData 上传文件并解析返回附件元数据', async () => {
    const fetchMock = fakeFetch({
      items: [
        {
          attachment: {
            attachment_id: 'att-1',
            kind: 'text',
            mime_type: 'text/plain',
            file_name: 'guide.txt',
            file_size: 11,
            summary: '测试附件内容',
            extracted_text: '测试附件内容',
            created_at: '2026-05-21T00:00:00Z',
          },
        },
      ],
    })
    vi.stubGlobal('fetch', fetchMock)

    const response = await uploadAttachments({
      baseUrl: 'http://api.test',
      userId: 'web-1',
      files: [new File(['hello world'], 'guide.txt', { type: 'text/plain' })],
    })

    expect(response.items[0].attachment.attachment_id).toBe('att-1')

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('http://api.test/chat/attachments')
    expect(init.method).toBe('POST')
    expect(init.body).toBeInstanceOf(FormData)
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

describe('fetchHotQuestions', () => {
  it('请求热点问题接口并返回列表', async () => {
    const fetchMock = fakeFetch({
      items: [
        { question: '食堂几点关门？', count: 3 },
        { question: '宿舍报修怎么申请？', count: 2 },
      ],
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await fetchHotQuestions('http://api.test/', 10)

    expect(result.items).toHaveLength(2)
    expect(result.items[0]).toEqual({ question: '食堂几点关门？', count: 3 })
    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/qa/hot-questions?limit=10',
    )
  })

  it('热点问题接口错误时透传 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch({ detail: '热点统计暂不可用' }, { ok: false, status: 503 }),
    )

    await expect(fetchHotQuestions('http://api.test', 5)).rejects.toMatchObject({
      status: 503,
      message: '热点统计暂不可用',
    })
  })
})


describe('fetchRecommendations', () => {
  it('按推荐契约组装请求并返回列表', async () => {
    const fetchMock = fakeFetch({
      items: [
        {
          post_id: 'post-1',
          title: '宿舍报修怎么申请？',
          board: 'dorm',
          reco_score: 0.87,
          reason: '根据你的搜索与阅读兴趣推荐',
          content: '宿舍报修正文',
          author_name: '宿舍互助员',
          like_count: 73,
          comment_count: 12,
          liked_by_me: true,
          created_at: '2026-05-23T00:00:00Z',
        },
      ],
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await fetchRecommendations('http://api.test/', {
      userId: 'web-1',
      limit: 10,
      scene: 'feed',
    })

    expect(result.items).toHaveLength(1)
    expect(result.items[0]).toEqual({
      post_id: 'post-1',
      title: '宿舍报修怎么申请？',
      board: 'dorm',
      reco_score: 0.87,
      reason: '根据你的搜索与阅读兴趣推荐',
      content: '宿舍报修正文',
      author_name: '宿舍互助员',
      like_count: 73,
      comment_count: 12,
      liked_by_me: true,
      created_at: '2026-05-23T00:00:00Z',
    })
    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/reco/recommendations?user_id=web-1&limit=10&scene=feed&sort=recommended',
    )
  })

  it('未传参数时使用默认 limit 和 scene', async () => {
    const fetchMock = fakeFetch({ items: [] })
    vi.stubGlobal('fetch', fetchMock)

    await fetchRecommendations('http://api.test', { userId: '' })

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/reco/recommendations?limit=10&scene=feed&sort=recommended',
    )
  })

  it('传入 hot 排序时拼接 sort 参数', async () => {
    const fetchMock = fakeFetch({ items: [] })
    vi.stubGlobal('fetch', fetchMock)

    await fetchRecommendations('http://api.test', {
      userId: 'web-1',
      sort: 'hot',
    })

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/reco/recommendations?user_id=web-1&limit=10&scene=feed&sort=hot',
    )
  })

  it('传入 latest 排序时拼接 sort 参数', async () => {
    const fetchMock = fakeFetch({ items: [] })
    vi.stubGlobal('fetch', fetchMock)

    await fetchRecommendations('http://api.test', {
      userId: 'web-1',
      sort: 'latest',
    })

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/reco/recommendations?user_id=web-1&limit=10&scene=feed&sort=latest',
    )
  })

  it('开启已消费过滤调试参数时拼接 disable_consumed_filter', async () => {
    const fetchMock = fakeFetch({ items: [] })
    vi.stubGlobal('fetch', fetchMock)

    await fetchRecommendations('http://api.test', {
      userId: 'web-1',
      disableConsumedFilter: true,
    })

    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/reco/recommendations?user_id=web-1&limit=10&scene=feed&sort=recommended&disable_consumed_filter=true',
    )
  })

  it('推荐接口错误时透传 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch(
        { detail: '推荐服务尚未接入真实数据，请稍后再试。' },
        { ok: false, status: 503 },
      ),
    )

    await expect(
      fetchRecommendations('http://api.test', { userId: 'web-1' }),
    ).rejects.toMatchObject({
      status: 503,
      message: '推荐服务尚未接入真实数据，请稍后再试。',
    })
  })
})
