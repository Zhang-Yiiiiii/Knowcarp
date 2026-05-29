import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import userEvent from '@testing-library/user-event'
import { ChatPage } from './ChatPage'
import {
  resetSettingsStore,
  SETTINGS_STORAGE_KEY,
} from '../features/settings/settingsStore'

beforeEach(() => {
  localStorage.clear()
  resetSettingsStore()
})

afterEach(() => {
  resetSettingsStore()
  vi.unstubAllGlobals()
})

function renderChatPage(path = '/chat') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ChatPage />
    </MemoryRouter>,
  )
}

function getChatSection() {
  return screen.getByRole('region', { name: '聊天' })
}

function getSidebar() {
  return screen.getByRole('complementary', { name: '历史会话' })
}

async function findTextInChat(text: string | RegExp) {
  const elements = await screen.findAllByText(text)
  const chatSection = getChatSection()
  const match = elements.find((element) => chatSection.contains(element))
  if (!match) {
    throw new Error(`聊天主区未找到文本：${String(text)}`)
  }
  return match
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

function createJsonResponse(payload: unknown) {
  return {
    ok: true,
    status: 200,
    json: async () => payload,
  }
}

function createNoContentResponse() {
  return {
    ok: true,
    status: 204,
    json: async () => undefined,
  }
}

function createErrorResponse(status: number, detail: string) {
  return {
    ok: false,
    status,
    json: async () => ({ detail }),
  }
}

function createConversationFixtures() {
  return {
    items: [
      {
        conversation_id: 'conv-1',
        user_id: 'web-1',
        knowledge_base_id: 'campus_knowledge',
        title: '图书馆几点关门？',
        created_at: '2026-05-21T00:00:00Z',
        updated_at: '2026-05-21T00:01:00Z',
        last_message_at: '2026-05-21T00:01:00Z',
        last_message_preview: '图书馆借阅区开放到 22:00。',
        message_count: 2,
      },
      {
        conversation_id: 'conv-2',
        user_id: 'web-1',
        knowledge_base_id: 'campus_knowledge',
        title: '食堂几点关门？',
        created_at: '2026-05-22T00:00:00Z',
        updated_at: '2026-05-22T00:01:00Z',
        last_message_at: '2026-05-22T00:01:00Z',
        last_message_preview: '大学城食堂通常到 21:30。',
        message_count: 2,
      },
    ],
    details: {
      'conv-1': {
        conversation_id: 'conv-1',
        user_id: 'web-1',
        knowledge_base_id: 'campus_knowledge',
        title: '图书馆几点关门？',
        created_at: '2026-05-21T00:00:00Z',
        updated_at: '2026-05-21T00:01:00Z',
        messages: [
          {
            message_id: 'msg-user-1',
            role: 'user',
            content: '图书馆几点关门？',
            created_at: '2026-05-21T00:00:00Z',
            parent_message_id: null,
            mode: null,
            sources: [],
          },
          {
            message_id: 'msg-asst-1',
            role: 'assistant',
            content: '图书馆借阅区开放到 22:00。',
            created_at: '2026-05-21T00:00:01Z',
            parent_message_id: 'msg-user-1',
            mode: 'rag+llm',
            sources: [],
          },
        ],
      },
      'conv-2': {
        conversation_id: 'conv-2',
        user_id: 'web-1',
        knowledge_base_id: 'campus_knowledge',
        title: '食堂几点关门？',
        created_at: '2026-05-22T00:00:00Z',
        updated_at: '2026-05-22T00:01:00Z',
        messages: [
          {
            message_id: 'msg-user-2',
            role: 'user',
            content: '食堂几点关门？',
            created_at: '2026-05-22T00:00:00Z',
            parent_message_id: null,
            mode: null,
            sources: [],
          },
          {
            message_id: 'msg-asst-2',
            role: 'assistant',
            content: '大学城食堂通常到 21:30。',
            created_at: '2026-05-22T00:00:01Z',
            parent_message_id: 'msg-user-2',
            mode: 'rag+llm',
            sources: [],
          },
        ],
      },
    },
  }
}

function createChatPageFetchMock(options?: {
  chatResponse?: Record<string, unknown>
  streamResponse?: ReadableStream<Uint8Array>
  deleteErrorStatus?: number
  deleteErrorDetail?: string
}) {
  const fixtures = createConversationFixtures()

  return vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    const requestUrl = new URL(url)
    const { pathname, searchParams } = requestUrl
    const method = init?.method ?? 'GET'

    if (pathname === '/reco/leaderboard') {
      return Promise.resolve(EMPTY_LEADERBOARD_RESPONSE)
    }

    if (pathname === '/chat/conversations' && method === 'GET') {
      const query = searchParams.get('q')?.trim() ?? ''
      const items = query
        ? fixtures.items.filter(
            (item) =>
              item.title.includes(query) ||
              item.last_message_preview.includes(query),
          )
        : fixtures.items
      return Promise.resolve(createJsonResponse({ items }))
    }

    if (
      pathname.startsWith('/chat/conversations/') &&
      pathname.endsWith('/messages') &&
      method === 'GET'
    ) {
      const conversationId = pathname.split('/')[3]
      return Promise.resolve(
        createJsonResponse(
          fixtures.details[conversationId as keyof typeof fixtures.details],
        ),
      )
    }

    if (
      pathname.startsWith('/chat/conversations/') &&
      !pathname.endsWith('/messages') &&
      method === 'DELETE'
    ) {
      if (options?.deleteErrorStatus) {
        return Promise.resolve(
          createErrorResponse(
            options.deleteErrorStatus,
            options.deleteErrorDetail ?? 'Not Found',
          ),
        )
      }
      const conversationId = pathname.split('/')[3]
      fixtures.items = fixtures.items.filter(
        (item) => item.conversation_id !== conversationId,
      )
      delete fixtures.details[conversationId as keyof typeof fixtures.details]
      return Promise.resolve(createNoContentResponse())
    }

    if (pathname === '/chat/messages/stream') {
      return Promise.resolve({
        ok: true,
        status: 200,
        body: options?.streamResponse,
      })
    }

    if (pathname === '/chat/messages' && method === 'POST') {
      return Promise.resolve(
        createJsonResponse(
          options?.chatResponse ?? {
            conversation_id: 'conv-3',
            message: {
              message_id: 'a-3',
              role: 'assistant',
              content: '图书馆借阅区开放到 22:00。',
              created_at: '2026-05-21T00:00:00Z',
              parent_message_id: 'u-1',
            },
            mode: 'rag+llm',
            knowledge_base_id: 'campus_knowledge',
            sources: [],
            finish_reason: 'stop',
          },
        ),
      )
    }

    return Promise.resolve(EMPTY_LEADERBOARD_RESPONSE)
  })
}

describe('ChatPage', () => {
  it('初始展示空状态引导语', () => {
    vi.stubGlobal('fetch', createChatPageFetchMock())
    renderChatPage()

    expect(screen.getByText(/你好，我是博学小鲤/)).toBeInTheDocument()
    expect(within(getSidebar()).getByText('最近')).toBeInTheDocument()
  })

  it('从 draft query 参数预填输入框且不会自动发送', () => {
    const fetchMock = createChatPageFetchMock()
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
    vi.stubGlobal('fetch', createChatPageFetchMock())
    const user = userEvent.setup()
    renderChatPage()

    await user.type(screen.getByLabelText('消息输入框'), '图书馆几点关门？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(await findTextInChat('图书馆借阅区开放到 22:00。')).toBeInTheDocument()
    expect(await findTextInChat('图书馆几点关门？')).toBeInTheDocument()
  })

  it('开启聊天流式输出后走流式接口并展示回答', async () => {
    localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({ chatStreamEnabled: true }),
    )
    const fetchMock = createChatPageFetchMock({
      streamResponse: createTextStream([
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
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()
    renderChatPage()

    await user.type(screen.getByLabelText('消息输入框'), '图书馆几点关门？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(await findTextInChat('图书馆借阅区开放到 22:00。')).toBeInTheDocument()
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
      createChatPageFetchMock({ streamResponse: controlled.stream }),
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

    expect(await findTextInChat('正在检索知识库')).toBeInTheDocument()

    controlled.push('event: message.status\n')
    controlled.push(
      'data: {"conversation_id":"conv-1","message_id":"a-1","phase":"tool_calling","label":"正在调用工具 · retrieve_campus_knowledge","tool_name":"retrieve_campus_knowledge"}\n\n',
    )

    expect(
      await findTextInChat('正在调用工具 · retrieve_campus_knowledge'),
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
      vi.fn().mockImplementation((url: string) => {
        if (url.includes('/reco/leaderboard')) {
          return Promise.resolve({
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
          })
        }
        return Promise.resolve(createJsonResponse({ items: createConversationFixtures().items }))
      }),
    )
    const user = userEvent.setup()
    renderChatPage()

    const row = await screen.findByRole('button', { name: /图书馆关门时间/ })
    await user.click(row)

    const input = screen.getByLabelText<HTMLTextAreaElement>('消息输入框')
    expect(input.value).toBe('图书馆几点关门？')
  })

  it('点击左侧历史会话会加载该会话消息', async () => {
    vi.stubGlobal('fetch', createChatPageFetchMock())
    const user = userEvent.setup()
    renderChatPage()

    await user.click(await within(getSidebar()).findByText('图书馆几点关门？'))

    expect(await findTextInChat('图书馆借阅区开放到 22:00。')).toBeInTheDocument()
  })

  it('搜索会话时会带上 q 查询参数', async () => {
    const fetchMock = createChatPageFetchMock()
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()
    renderChatPage()

    await user.type(screen.getByLabelText('搜索会话'), '图书馆')

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([url]) =>
          String(url).includes('/chat/conversations') &&
          String(url).includes('q=%E5%9B%BE%E4%B9%A6%E9%A6%86'),
        ),
      ).toBe(true)
    })
  })

  it('点击侧栏新对话会清空当前线程但保留历史列表', async () => {
    vi.stubGlobal('fetch', createChatPageFetchMock())
    const user = userEvent.setup()
    renderChatPage('/chat?conversation_id=conv-1')

    expect(await findTextInChat('图书馆借阅区开放到 22:00。')).toBeInTheDocument()

    await user.click(within(getSidebar()).getByRole('button', { name: '新对话' }))

    expect(await screen.findByText(/你好，我是博学小鲤/)).toBeInTheDocument()
    expect(within(getSidebar()).getByText('图书馆几点关门？')).toBeInTheDocument()
  })

  it('点击侧栏开关按钮会隐藏并重新显示历史侧栏', async () => {
    vi.stubGlobal('fetch', createChatPageFetchMock())
    const user = userEvent.setup()
    renderChatPage()

    expect(await screen.findByRole('complementary', { name: '历史会话' })).toBeInTheDocument()

    await user.click(within(getSidebar()).getByRole('button', { name: '收起边栏' }))

    expect(screen.queryByRole('complementary', { name: '历史会话' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '打开边栏' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '打开边栏' }))

    expect(screen.getByRole('complementary', { name: '历史会话' })).toBeInTheDocument()
  })

  it('删除当前会话后会从侧栏移除并回到空白线程', async () => {
    vi.stubGlobal('fetch', createChatPageFetchMock())
    const user = userEvent.setup()
    renderChatPage('/chat?conversation_id=conv-1')

    expect(await findTextInChat('图书馆借阅区开放到 22:00。')).toBeInTheDocument()

    await user.click(
      screen.getByRole('button', { name: '会话操作 图书馆几点关门？' }),
    )
    await user.click(screen.getByRole('menuitem', { name: '删除' }))

    await waitFor(() => {
      expect(within(getSidebar()).queryByText('图书馆几点关门？')).not.toBeInTheDocument()
    })
    expect(await screen.findByText(/你好，我是博学小鲤/)).toBeInTheDocument()
  })

  it('删除失败时保留当前会话并展示稳定错误提示', async () => {
    vi.stubGlobal(
      'fetch',
      createChatPageFetchMock({
        deleteErrorStatus: 404,
        deleteErrorDetail: 'Not Found',
      }),
    )
    const user = userEvent.setup()
    renderChatPage('/chat?conversation_id=conv-1')

    expect(await findTextInChat('图书馆借阅区开放到 22:00。')).toBeInTheDocument()

    await user.click(
      screen.getByRole('button', { name: '会话操作 图书馆几点关门？' }),
    )
    await user.click(screen.getByRole('menuitem', { name: '删除' }))

    expect(await screen.findByText('删除会话失败，请确认后端已更新并重试。')).toBeInTheDocument()
    expect(within(getSidebar()).getByText('图书馆几点关门？')).toBeInTheDocument()
    expect(screen.getByText('图书馆借阅区开放到 22:00。')).toBeInTheDocument()
  })
})
