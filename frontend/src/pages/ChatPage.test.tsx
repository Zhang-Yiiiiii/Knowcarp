import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import userEvent from '@testing-library/user-event'
import { ChatPage } from './ChatPage'
import { SETTINGS_STORAGE_KEY } from '../features/settings/settingsStore'

beforeEach(() => {
  localStorage.clear()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

function renderChatPage(path = '/chat') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ChatPage />
    </MemoryRouter>,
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

/** 给排行榜 GET 请求返回的默认空响应，避免污染聊天断言。 */
const EMPTY_LEADERBOARD_RESPONSE = {
  ok: true,
  status: 200,
  json: async () => ({
    window: 'daily',
    data_source: 'real',
    computed_at: null,
    items: [],
  }),
}

describe('ChatPage', () => {
  it('初始展示空状态引导语', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(EMPTY_LEADERBOARD_RESPONSE),
    )
    renderChatPage()

    expect(screen.getByText(/你好，我是博学小鲤/)).toBeInTheDocument()
  })

  it('从 draft query 参数预填输入框且不会自动发送', () => {
    const fetchMock = vi.fn().mockResolvedValue(EMPTY_LEADERBOARD_RESPONSE)
    vi.stubGlobal('fetch', fetchMock)

    renderChatPage(
      '/chat?draft=%E9%A3%9F%E5%A0%82%E5%87%A0%E7%82%B9%E5%85%B3%E9%97%A8%EF%BC%9F',
    )

    expect(screen.getByLabelText('消息输入框')).toHaveValue('食堂几点关门？')
    // 挂载只会拉排行榜，绝不能触发聊天发送（POST /chat/messages）。
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes('/chat/messages'),
      ),
    ).toBe(false)
  })

  it('发送问题后展示用户消息与 assistant 回复', async () => {
    const chatResponse = {
      ok: true,
      status: 200,
      json: async () => ({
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
      }),
    }
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation((url: string) =>
        Promise.resolve(
          url.includes('/reco/leaderboard') ? EMPTY_LEADERBOARD_RESPONSE : chatResponse,
        ),
      ),
    )
    const user = userEvent.setup()
    renderChatPage()

    await user.type(screen.getByLabelText('消息输入框'), '图书馆几点关门？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(
      await screen.findByText('图书馆借阅区开放到 22:00。'),
    ).toBeInTheDocument()
    expect(screen.getByText('图书馆几点关门？')).toBeInTheDocument()
  })

  it('开启聊天流式输出后走流式接口并展示回答', async () => {
    localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({ chatStreamEnabled: true }),
    )
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url.includes('/reco/leaderboard')) {
        return Promise.resolve(EMPTY_LEADERBOARD_RESPONSE)
      }

      return Promise.resolve({
        ok: true,
        status: 200,
        body: createTextStream([
          'event: conversation.started\n',
          'data: {"conversation_id":"conv-1","user_message_id":"u-1",',
          '"assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
          'event: message.status\n',
          'data: {"conversation_id":"conv-1","message_id":"a-1",',
          '"phase":"responding","label":"正在组织回答"}\n\n',
          'event: message.delta\n',
          'data: {"conversation_id":"conv-1","message_id":"a-1",',
          '"delta":"图书馆借阅区开放到 22:00。"}\n\n',
          'event: message.completed\n',
          'data: {"conversation_id":"conv-1","message":{"message_id":"a-1",',
          '"role":"assistant","content":"图书馆借阅区开放到 22:00。",',
          '"created_at":"2026-05-21T00:00:00Z","parent_message_id":"u-1"},',
          '"mode":"rag+llm","knowledge_base_id":"campus_knowledge",',
          '"sources":[],"finish_reason":"stop"}\n\n',
        ]),
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()
    renderChatPage()

    await user.type(screen.getByLabelText('消息输入框'), '图书馆几点关门？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(
      await screen.findByText('图书馆借阅区开放到 22:00。'),
    ).toBeInTheDocument()
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes('/chat/messages/stream'),
      ),
    ).toBe(true)
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes('/chat/messages') &&
        !String(url).includes('/chat/messages/stream'),
      ),
    ).toBe(false)
  })

  it('流式阶段状态会在页面中展示，并把回答按 Markdown 渲染', async () => {
    localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({ chatStreamEnabled: true }),
    )
    const controlled = createControlledTextStream()
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation((url: string) =>
        Promise.resolve(
          url.includes('/reco/leaderboard')
            ? EMPTY_LEADERBOARD_RESPONSE
            : {
                ok: true,
                status: 200,
                body: controlled.stream,
              },
        ),
      ),
    )
    const user = userEvent.setup()
    renderChatPage()

    await user.type(screen.getByLabelText('消息输入框'), '图书馆几点关门？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    await Promise.resolve()
    controlled.push('event: conversation.started\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","user_message_id":"u-1","assistant_message_id":"a-1","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}\n\n',
    )
    controlled.push('event: message.status\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"retrieving","label":"正在检索知识库"}\n\n',
    )

    expect(await screen.findByText('正在检索知识库')).toBeInTheDocument()

    controlled.push('event: message.status\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"tool_calling","label":"正在调用工具 · retrieve_campus_knowledge","tool_name":"retrieve_campus_knowledge"}\n\n',
    )

    expect(
      await screen.findByText('正在调用工具 · retrieve_campus_knowledge'),
    ).toBeInTheDocument()

    controlled.push('event: message.status\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"responding","label":"正在组织回答"}\n\n',
    )
    controlled.push('event: message.delta\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","message_id":"a-1","delta":"## 借阅区\\n- 开放到 22:00。"}\n\n',
    )
    controlled.push('event: message.completed\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","message":{"message_id":"a-1","role":"assistant","content":"## 借阅区\\n- 开放到 22:00。","created_at":"2026-05-21T00:00:00Z","parent_message_id":"u-1"},"mode":"rag+llm","knowledge_base_id":"campus_knowledge","sources":[],"finish_reason":"stop"}\n\n',
    )
    controlled.close()

    expect(
      await screen.findByRole('heading', { level: 2, name: '借阅区' }),
    ).toBeInTheDocument()
    expect(screen.getByText('开放到 22:00。')).toBeInTheDocument()
  })

  it('点击排行榜条目会把样例问题预填到输入框', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          window: 'daily',
          data_source: 'real',
          computed_at: null,
          items: [
            {
              rank: 1,
              representative: '图书馆关门时间',
              count: 5,
              sample_question: '图书馆几点关门？',
            },
          ],
        }),
      }),
    )
    const user = userEvent.setup()
    renderChatPage()

    const row = await screen.findByRole('button', { name: /图书馆关门时间/ })
    await user.click(row)

    const input = screen.getByLabelText<HTMLTextAreaElement>('消息输入框')
    expect(input.value).toBe('图书馆几点关门？')
  })
})
