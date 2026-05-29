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

function createControlledTextStream() {
  const encoder = new TextEncoder()
  let controller: ReadableStreamDefaultController<Uint8Array> | null = null

  return {
    stream: new ReadableStream<Uint8Array>({
      start(nextController) {
        controller = nextController
      },
    }),
    push(chunk: string) {
      controller?.enqueue(encoder.encode(chunk))
    },
    close() {
      controller?.close()
    },
  }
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

  it('发送前先上传附件并把附件挂到用户消息上', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce({
          ok: true,
          status: 201,
          json: async () => ({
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
          }),
        })
        .mockResolvedValueOnce({
          ok: true,
          status: 200,
          json: async () => ({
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
          }),
        }),
    )

    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send(
        '请阅读附件',
        [new File(['hello world'], 'guide.txt', { type: 'text/plain' })],
      )
    })

    expect(result.current.messages[0]).toMatchObject({
      role: 'user',
      content: '请阅读附件',
      attachments: [
        {
          fileName: 'guide.txt',
          kind: 'text',
        },
      ],
    })
    expect(result.current.messages[1].content).toBe('我已阅读附件。')
  })

  it('附件发送失败时提示已回收并要求重新上传', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce({
          ok: true,
          status: 201,
          json: async () => ({
            items: [
              {
                attachment: {
                  attachment_id: 'att-1',
                  kind: 'docx',
                  mime_type:
                    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                  file_name: 'guide.docx',
                  file_size: 128,
                  summary: 'Word 文档摘要',
                  extracted_text: 'Word 文档正文',
                  created_at: '2026-05-21T00:00:00Z',
                },
              },
            ],
          }),
        })
        .mockResolvedValueOnce({
          ok: false,
          status: 400,
          json: async () => ({ detail: 'Agent 调用失败' }),
        }),
    )
    const { result } = renderHook(() => useChat(options))

    await act(async () => {
      await result.current.send(
        '请阅读这个 Word',
        [
          new File(['docx'], 'guide.docx', {
            type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
          }),
        ],
      )
    })

    expect(result.current.error).toBe(
      '附件发送失败：Agent 调用失败。已回收附件，请重新上传。',
    )
    expect(result.current.messages[0]).toMatchObject({
      status: 'error',
      attachments: [{ fileName: 'guide.docx', kind: 'docx' }],
    })
  })

  it('启用流式后按增量事件拼接 assistant 回复', async () => {
    stubChatStream([
      'event: conversation.started\n',
      'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1",',
      '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
      'event: message.status\n',
      'data: {"conversation_id":"conv-1","message_id":"a-1",',
      '"phase":"responding","label":"正在组织回答"}\n\n',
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
      activity: undefined,
    })
    expect(result.current.conversationId).toBe('conv-1')
  })

  it('流式过程中会更新 assistant 阶段状态', async () => {
    const controlled = createControlledTextStream()
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        body: controlled.stream,
      }),
    )
    const { result } = renderHook(() =>
      useChat({ ...options, enableStreaming: true }),
    )

    let sendPromise: Promise<void> | undefined
    await act(async () => {
      sendPromise = result.current.send('图书馆几点关门？')
      await Promise.resolve()
    })

    await act(async () => {
      controlled.push('event: conversation.started\n')
      controlled.push(
        'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1","assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
      )
      controlled.push('event: message.status\n')
      controlled.push(
        'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"retrieving","label":"正在检索知识库"}\n\n',
      )
      await Promise.resolve()
    })

    expect(result.current.messages[1]).toMatchObject({
      id: 'a-1',
      status: 'pending',
      activity: {
        phase: 'retrieving',
        label: '正在检索知识库',
      },
    })

    await act(async () => {
      controlled.push('event: message.status\n')
      controlled.push(
        'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"tool_calling","label":"正在调用工具 · retrieve_campus_knowledge","tool_name":"retrieve_campus_knowledge"}\n\n',
      )
      await Promise.resolve()
    })

    expect(result.current.messages[1]).toMatchObject({
      activity: {
        phase: 'tool_calling',
        label: '正在调用工具 · retrieve_campus_knowledge',
        toolName: 'retrieve_campus_knowledge',
      },
    })

    await act(async () => {
      controlled.push('event: message.status\n')
      controlled.push(
        'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"responding","label":"正在组织回答"}\n\n',
      )
      controlled.push('event: message.delta\n')
      controlled.push(
        'data: {"conversation_id":"conv-1","message_id":"a-1","delta":"## 借阅区"}\n\n',
      )
      controlled.push('event: message.completed\n')
      controlled.push(
        'data: {"conversation_id":"conv-1","message":{"message_id":"a-1","role":"assistant","content":"## 借阅区\\n- 开放到 22:00。","created_at":"2026-05-21T00:00:00Z","parent_message_id":"msg-user-1"},"mode":"rag+llm","knowledge_base_id":"campus_knowledge","sources":[],"finish_reason":"stop"}\n\n',
      )
      controlled.close()
      await sendPromise
    })

    expect(result.current.messages[1]).toMatchObject({
      status: 'sent',
      content: '## 借阅区\n- 开放到 22:00。',
      activity: undefined,
    })
  })

  it('流式失败时把未完成的 assistant 标记为 error', async () => {
    stubChatStream([
      'event: conversation.started\n',
      'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1",',
      '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
      'event: message.status\n',
      'data: {"conversation_id":"conv-1","message_id":"a-1",',
      '"phase":"retrieving","label":"正在检索知识库"}\n\n',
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
      activity: undefined,
    })
  })

  it('带附件的流式失败会提示重新上传附件', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValueOnce({
          ok: true,
          status: 201,
          json: async () => ({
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
          }),
        })
        .mockResolvedValueOnce({
          ok: true,
          status: 200,
          body: createTextStream([
            'event: conversation.started\n',
            'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1",',
            '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
            'event: error\n',
            'data: {"detail":"流式生成失败"}\n\n',
          ]),
        }),
    )
    const { result } = renderHook(() =>
      useChat({ ...options, enableStreaming: true }),
    )

    await act(async () => {
      await result.current.send(
        '请阅读这个附件',
        [new File(['hello'], 'guide.txt', { type: 'text/plain' })],
      )
    })

    expect(result.current.error).toBe(
      '附件发送失败：流式生成失败。已回收附件，请重新上传。',
    )
  })

  it('流正常结束但缺少 message.completed 时不会卡在 pending', async () => {
    // 模拟后端连接中断 / 提前关闭：只发到 delta 就 close，没有 completed 也没有 error。
    stubChatStream([
      'event: conversation.started\n',
      'data: {"conversation_id":"conv-1","user_message_id":"msg-user-1",',
      '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
      'event: message.delta\n',
      'data: {"conversation_id":"conv-1","message_id":"a-1",',
      '"delta":"图书馆借阅区"}\n\n',
    ])
    const { result } = renderHook(() =>
      useChat({ ...options, enableStreaming: true }),
    )

    await act(async () => {
      await result.current.send('图书馆几点关门？')
    })

    expect(result.current.messages[1]).toMatchObject({
      id: 'a-1',
      status: 'error',
      activity: undefined,
    })
    expect(result.current.error).toBe('回答未完成，请稍后重试。')
    expect(result.current.isSending).toBe(false)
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

  it('hydrateConversation 用历史消息替换当前线程', () => {
    const { result } = renderHook(() => useChat(options))

    act(() => {
      result.current.hydrateConversation('conv-history', [
        {
          id: 'msg-user-1',
          role: 'user',
          content: '图书馆几点关门？',
          status: 'sent',
          createdAt: '2026-05-21T00:00:00Z',
        },
        {
          id: 'msg-asst-1',
          role: 'assistant',
          content: '图书馆借阅区开放到 22:00。',
          status: 'sent',
          createdAt: '2026-05-21T00:00:01Z',
          mode: 'rag+llm',
          sources: [],
        },
      ])
    })

    expect(result.current.conversationId).toBe('conv-history')
    expect(result.current.messages).toHaveLength(2)
    expect(result.current.messages[1]).toMatchObject({
      role: 'assistant',
      content: '图书馆借阅区开放到 22:00。',
    })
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
