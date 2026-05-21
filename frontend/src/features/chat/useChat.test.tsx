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
})
