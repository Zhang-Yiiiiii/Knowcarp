// 聊天会话状态 Hook：维护消息列表、会话 ID，并调用后端发送消息。

import { useCallback, useState } from 'react'
import type { ChatMessage } from './types'
import { sendMessage } from '../../api/chatApi'
import { ApiError } from '../../api/client'
import { generateId } from '../../utils/id'

export interface UseChatOptions {
  apiBaseUrl: string
  userId: string
}

export interface UseChatResult {
  messages: ChatMessage[]
  conversationId: string | null
  isSending: boolean
  error: string | null
  send: (content: string) => Promise<void>
  reset: () => void
}

export function useChat({ apiBaseUrl, userId }: UseChatOptions): UseChatResult {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const send = useCallback(
    async (rawContent: string) => {
      const content = rawContent.trim()
      if (!content || isSending) {
        return
      }

      const userMessage: ChatMessage = {
        id: generateId('msg-user'),
        role: 'user',
        content,
        status: 'sent',
        createdAt: new Date().toISOString(),
      }
      setMessages((prev) => [...prev, userMessage])
      setIsSending(true)
      setError(null)

      try {
        const response = await sendMessage({
          baseUrl: apiBaseUrl,
          content,
          conversationId,
          userId,
          messageId: userMessage.id,
        })
        setConversationId(response.conversation_id)
        setMessages((prev) => [
          ...prev,
          {
            id: response.message.message_id,
            role: 'assistant',
            content: response.message.content,
            status: 'sent',
            createdAt: response.message.created_at,
            mode: response.mode,
            sources: response.sources.map((source) => ({
              fileName: source.file_name,
              snippet: source.snippet,
              score: source.score,
            })),
          },
        ])
      } catch (err) {
        const message =
          err instanceof ApiError ? err.message : '发送失败，请稍后重试。'
        setError(message)
        setMessages((prev) =>
          prev.map((item) =>
            item.id === userMessage.id ? { ...item, status: 'error' } : item,
          ),
        )
      } finally {
        setIsSending(false)
      }
    },
    [apiBaseUrl, userId, conversationId, isSending],
  )

  const reset = useCallback(() => {
    setMessages([])
    setConversationId(null)
    setError(null)
  }, [])

  return { messages, conversationId, isSending, error, send, reset }
}
