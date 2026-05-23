import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ChatPage } from './ChatPage'

beforeEach(() => {
  localStorage.clear()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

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
    render(<ChatPage />)

    expect(screen.getByText(/你好，我是博学小鲤/)).toBeInTheDocument()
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
    render(<ChatPage />)

    await user.type(screen.getByLabelText('消息输入框'), '图书馆几点关门？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(
      await screen.findByText('图书馆借阅区开放到 22:00。'),
    ).toBeInTheDocument()
    expect(screen.getByText('图书馆几点关门？')).toBeInTheDocument()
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
    render(<ChatPage />)

    const row = await screen.findByRole('button', { name: /图书馆关门时间/ })
    await user.click(row)

    const input = screen.getByLabelText<HTMLTextAreaElement>('消息输入框')
    expect(input.value).toBe('图书馆几点关门？')
  })
})
