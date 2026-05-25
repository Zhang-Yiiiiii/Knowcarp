import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { useChat } from './useChat'

afterEach(() => {
  vi.unstubAllGlobals()
})

function stubChatSuccess(content: string) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        conversation_id: 'conv-1',
        message: {
          message_id: 'a-1',
          role: 'assistant',
          content,
          created_at: '2026-05-21T00:00:00Z',
          parent_message_id: 'u-1',
        },
        mode: 'rag+llm',
        knowledge_base_id: 'campus_knowledge',
        sources: [],
        finish_reason: 'stop',
      }),
    }),
  )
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

function stubChatStream(chunks: string[]) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      body: createTextStream(chunks),
    }),
  )
}

const options = { apiBaseUrl: 'http://api.test', userId: 'web-1' }

describe('useChat', () => {
  it('发送消息后追加用户消息与 assistant 回复', async () => {
    stubChatSuccess('图书馆借阅区开放到 22:00。')
    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send('图书馆几点关门？')
    })

    expect(result.current.messages).toHaveLength(2)
    expect(result.current.messages[0]).toMatchObject({
      role: 'user',
      content: '图书馆几点关门？',
    })
    expect(result.current.messages[1]).toMatchObject({
      role: 'assistant',
      content: '图书馆借阅区开放到 22:00。',
    })
    expect(result.current.conversationId).toBe('conv-1')
  })

  it('空白内容不触发请求', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send('   ')
    })

    expect(fetchMock).not.toHaveBeenCalled()
    expect(result.current.messages).toHaveLength(0)
  })

  it('后端失败时记录错误并把用户消息标记为 error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 400,
        json: async () => ({ detail: 'Agent 调用失败' }),
      }),
    )
    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send('会出错的问题')
    })

    expect(result.current.error).toBe('Agent 调用失败')
    expect(result.current.messages[0].status).toBe('error')
  })

  it('启用流式后按增量事件拼接 assistant 回复', async () => {
    stubChatStream([
      'event: conversation.started\n',
      'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1",',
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
      '"created_at":"2026-05-21T00:00:00Z","parent_message_id":"msg-user-1"},',
      '"mode":"rag+llm","knowledge_base_id":"campus_knowledge",',
      '"sources":[],"finish_reason":"stop"}\n\n',
    ])
    const { result } = renderHook(() =>
      useChat({ ...options, enableStreaming: true }),
    )

    await act(async () => {
      await result.current.send('图书馆几点关门？')
    })

    expect(result.current.messages).toHaveLength(2)
    expect(result.current.messages[1]).toMatchObject({
      id: 'a-1',
      role: 'assistant',
      content: '图书馆借阅区开放到 22:00。',
      status: 'sent',
      mode: 'rag+llm',
    })
    expect(result.current.conversationId).toBe('conv-1')
  })

  it('流式失败时把未完成的 assistant 标记为 error', async () => {
    stubChatStream([
      'event: conversation.started\n',
      'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1",',
      '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
      'event: message.delta\n',
      'data: {"conversation_id":"conv-1","message_id":"a-1",',
      '"delta":"图书馆借阅区"}\n\n',
      'event: error\n',
      'data: {"detail":"流式生成失败"}\n\n',
    ])
    const { result } = renderHook(() =>
      useChat({ ...options, enableStreaming: true }),
    )

    await act(async () => {
      await result.current.send('图书馆几点关门？')
    })

    expect(result.current.error).toBe('流式生成失败')
    expect(result.current.messages[1]).toMatchObject({
      id: 'a-1',
      content: '图书馆借阅区',
      status: 'error',
    })
  })

  it('reset 清空消息与会话 ID', async () => {
    stubChatSuccess('回答')
    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send('问题')
    })
    act(() => {
      result.current.reset()
    })

    expect(result.current.messages).toHaveLength(0)
    expect(result.current.conversationId).toBeNull()
  })

  it('把后端 grounding 映射为 camelCase 挂到 assistant 消息', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          conversation_id: 'conv-1',
          message: {
            message_id: 'a-1',
            role: 'assistant',
            content: '抱歉，知识库暂无今年体测时间。',
            created_at: '2026-05-21T00:00:00Z',
            parent_message_id: 'u-1',
          },
          mode: 'rag+llm',
          knowledge_base_id: 'campus_knowledge',
          sources: [],
          finish_reason: 'stop',
          grounding: {
            answer_found: false,
            top_score: 0.44,
            contribution_suggestion: {
              title: '今年体测是什么时间',
              content: '求知道的同学解答～',
              board: 'general',
            },
          },
        }),
      }),
    )
    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send('今年体测是什么时间')
    })

    expect(result.current.messages[1].grounding).toEqual({
      answerFound: false,
      topScore: 0.44,
      contributionSuggestion: {
        title: '今年体测是什么时间',
        content: '求知道的同学解答～',
        board: 'general',
      },
    })
  })
})
