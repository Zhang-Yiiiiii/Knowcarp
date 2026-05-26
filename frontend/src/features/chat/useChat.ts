// 聊天会话状态 Hook：维护消息列表、会话 ID，并调用后端发送消息。

import { useCallback, useState } from 'react'
import type { ChatMessage } from './types'
import { sendMessage, sendMessageStream } from '../../api/chatApi'
import type { ChatResponse, SourceSnippet } from '../../api/types'
import { ApiError } from '../../api/client'
import { generateId } from '../../utils/id'

export interface UseChatOptions {
  apiBaseUrl: string
  userId: string
  enableStreaming?: boolean
}

export interface UseChatResult {
  messages: ChatMessage[]
  conversationId: string | null
  isSending: boolean
  error: string | null
  send: (content: string) => Promise<void>
  reset: () => void
}

export function useChat({
  apiBaseUrl,
  userId,
  enableStreaming = false,
}: UseChatOptions): UseChatResult {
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
        if (enableStreaming) {
          await sendMessageStream({
            baseUrl: apiBaseUrl,
            content,
            conversationId,
            userId,
            messageId: userMessage.id,
            onEvent: (event) => {
              if (event.event === 'conversation.started') {
                setConversationId(event.data.conversation_id)
                setMessages((prev) =>
                  ensurePendingAssistantMessage(
                    prev,
                    event.data.assistant_message_id,
                    event.data.mode,
                  ),
                )
                return
              }

              if (event.event === 'message.delta') {
                setConversationId(event.data.conversation_id)
                setMessages((prev) =>
                  appendAssistantDelta(
                    prev,
                    event.data.message_id,
                    event.data.delta,
                  ),
                )
                return
              }

              if (event.event === 'message.completed') {
                setConversationId(event.data.conversation_id)
                setMessages((prev) =>
                  finalizeAssistantMessage(prev, event.data),
                )
              }
            },
          })
          return
        }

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
            sources: mapSources(response.sources),
            grounding: mapGrounding(response.grounding),
          },
        ])
      } catch (err) {
        const message =
          err instanceof ApiError ? err.message : '发送失败，请稍后重试。'
        setError(message)
        setMessages((prev) =>
          markFailedMessage(prev, userMessage.id),
        )
      } finally {
        setIsSending(false)
      }
    },
    [apiBaseUrl, userId, conversationId, enableStreaming, isSending],
  )

  const reset = useCallback(() => {
    setMessages([])
    setConversationId(null)
    setError(null)
  }, [])

  return { messages, conversationId, isSending, error, send, reset }
}

function mapSources(sources: SourceSnippet[]): ChatMessage['sources'] {
  return sources.map((source) => ({
    fileName: source.file_name,
    snippet: source.snippet,
    score: source.score,
  }))
}

// 后端 grounding（snake_case，可空）映射成 ChatMessage 的 camelCase 结构。
function mapGrounding(
  grounding: ChatResponse['grounding'],
): ChatMessage['grounding'] {
  if (!grounding) {
    return undefined
  }
  return {
    answerFound: grounding.answer_found,
    topScore: grounding.top_score,
    contributionSuggestion: grounding.contribution_suggestion
      ? {
          title: grounding.contribution_suggestion.title,
          content: grounding.contribution_suggestion.content,
          board: grounding.contribution_suggestion.board,
        }
      : null,
  }
}

function ensurePendingAssistantMessage(
  messages: ChatMessage[],
  assistantMessageId: string,
  mode?: string,
): ChatMessage[] {
  let found = false
  const nextMessages = messages.map((message) => {
    if (message.id !== assistantMessageId) {
      return message
    }

    found = true
    return {
      ...message,
      status: 'pending' as const,
      mode: mode ?? message.mode,
    }
  })

  if (found) {
    return nextMessages
  }

  return [
    ...messages,
    {
      id: assistantMessageId,
      role: 'assistant',
      content: '',
      status: 'pending',
      createdAt: new Date().toISOString(),
      mode,
      sources: [],
    },
  ]
}

function appendAssistantDelta(
  messages: ChatMessage[],
  assistantMessageId: string,
  delta: string,
): ChatMessage[] {
  let found = false
  const nextMessages = messages.map((message) => {
    if (message.id !== assistantMessageId) {
      return message
    }

    found = true
    return {
      ...message,
      content: `${message.content}${delta}`,
      status: 'pending' as const,
    }
  })

  if (found) {
    return nextMessages
  }

  return [
    ...messages,
    {
      id: assistantMessageId,
      role: 'assistant',
      content: delta,
      status: 'pending',
      createdAt: new Date().toISOString(),
      sources: [],
    },
  ]
}

function finalizeAssistantMessage(
  messages: ChatMessage[],
  response: ChatResponse,
): ChatMessage[] {
  let found = false
  const nextMessages = messages.map((message) => {
    if (message.id !== response.message.message_id) {
      return message
    }

    found = true
    return {
      ...message,
      content: response.message.content,
      status: 'sent' as const,
      createdAt: response.message.created_at,
      mode: response.mode,
      sources: mapSources(response.sources),
      grounding: mapGrounding(response.grounding),
    }
  })

  if (found) {
    return nextMessages
  }

  return [
    ...messages,
    {
      id: response.message.message_id,
      role: 'assistant',
      content: response.message.content,
      status: 'sent',
      createdAt: response.message.created_at,
      mode: response.mode,
      sources: mapSources(response.sources),
      grounding: mapGrounding(response.grounding),
    },
  ]
}

function markFailedMessage(
  messages: ChatMessage[],
  userMessageId: string,
): ChatMessage[] {
  const pendingAssistant = [...messages]
    .reverse()
    .find((message) => message.role === 'assistant' && message.status === 'pending')

  const failedMessageId = pendingAssistant?.id ?? userMessageId
  return messages.map((message) =>
    message.id === failedMessageId
      ? { ...message, status: 'error' as const }
      : message,
  )
}
