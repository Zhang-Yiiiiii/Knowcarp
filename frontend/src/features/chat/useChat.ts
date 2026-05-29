// 聊天会话状态 Hook：维护消息列表、会话 ID，并调用后端发送消息。

import { useCallback, useState } from 'react'
import type { ChatMessage, ChatMessageActivity } from './types'
import { mapAttachments, mapGrounding, mapSources } from './messageMappers'
import {
  sendMessage,
  sendMessageStream,
  uploadAttachments,
} from '../../api/chatApi'
import type {
  ChatAttachment,
  ChatMessageStatusData,
  ChatResponse,
} from '../../api/types'
import { ApiError } from '../../api/client'
import { generateId } from '../../utils/id'

const DEFAULT_PENDING_ACTIVITY: ChatMessageActivity = {
  phase: 'thinking',
  label: '正在思考',
}

const RESPONDING_ACTIVITY: ChatMessageActivity = {
  phase: 'responding',
  label: '正在组织回答',
}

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
  send: (content: string, files?: File[]) => Promise<void>
  hydrateConversation: (
    conversationId: string,
    messages: ChatMessage[],
  ) => void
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
    async (rawContent: string, files: File[] = []) => {
      const content = rawContent.trim()
      if ((!content && files.length === 0) || isSending) {
        return
      }

      setIsSending(true)
      setError(null)

      let uploadedAttachments: ChatAttachment[] = []
      let userMessage: ChatMessage | null = null

      try {
        if (files.length > 0) {
          const uploadResponse = await uploadAttachments({
            baseUrl: apiBaseUrl,
            files,
            userId,
          })
          uploadedAttachments = uploadResponse.items.map((item) => item.attachment)
        }

        userMessage = {
          id: generateId('msg-user'),
          role: 'user',
          content: buildUserMessageContent(content, uploadedAttachments),
          status: 'sent',
          createdAt: new Date().toISOString(),
          attachments: mapAttachments(uploadedAttachments, {
            apiBaseUrl,
            userId,
          }),
        }
        setMessages((prev) => [...prev, userMessage as ChatMessage])

        if (enableStreaming) {
          let streamCompleted = false
          await sendMessageStream({
            baseUrl: apiBaseUrl,
            content,
            attachmentIds: uploadedAttachments.map(
              (attachment) => attachment.attachment_id,
            ),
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

              if (event.event === 'message.status') {
                setConversationId(event.data.conversation_id)
                setMessages((prev) =>
                  updateAssistantActivity(prev, event.data),
                )
                return
              }

              if (event.event === 'message.completed') {
                streamCompleted = true
                setConversationId(event.data.conversation_id)
                setMessages((prev) =>
                  finalizeAssistantMessage(prev, event.data),
                )
              }
            },
          })
          // 流正常结束但从未收到 message.completed（连接中断 / 后端提前关闭），
          // 否则 assistant 气泡会永远卡在 pending。
          if (!streamCompleted) {
            setError((prev) => prev ?? '回答未完成，请稍后重试。')
            setMessages((prev) => markFailedMessage(prev, userMessage!.id))
          }
          return
        }

        const response = await sendMessage({
          baseUrl: apiBaseUrl,
          content,
          attachmentIds: uploadedAttachments.map(
            (attachment) => attachment.attachment_id,
          ),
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
        const message = buildSendFailureMessage(err, uploadedAttachments)
        setError(message)
        if (userMessage !== null) {
          setMessages((prev) => markFailedMessage(prev, userMessage!.id))
        }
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

  const hydrateConversation = useCallback(
    (nextConversationId: string, nextMessages: ChatMessage[]) => {
      setConversationId(nextConversationId)
      setMessages(nextMessages)
      setIsSending(false)
      setError(null)
    },
    [],
  )

  return {
    messages,
    conversationId,
    isSending,
    error,
    send,
    hydrateConversation,
    reset,
  }
}

function buildUserMessageContent(
  content: string,
  attachments: ChatAttachment[],
): string {
  if (content) {
    return content
  }
  void attachments
  return ''
}

function buildSendFailureMessage(
  error: unknown,
  uploadedAttachments: ChatAttachment[],
): string {
  if (error instanceof ApiError) {
    const detail = (error.message || '发送失败，请稍后重试。').trim()
    if (uploadedAttachments.length === 0) {
      return detail
    }
    if (detail.includes('已回收附件，请重新上传')) {
      return detail.startsWith('附件发送失败')
        ? detail
        : `附件发送失败：${detail}`
    }
    return detail.startsWith('附件发送失败')
      ? `${ensureSentencePunctuation(detail)}已回收附件，请重新上传。`
      : `附件发送失败：${ensureSentencePunctuation(detail)}已回收附件，请重新上传。`
  }

  if (uploadedAttachments.length > 0) {
    return '附件发送失败，请检查网络后重新上传附件。'
  }
  return '发送失败，请稍后重试。'
}

function ensureSentencePunctuation(message: string): string {
  if (/[。！？.!?]$/.test(message)) {
    return message
  }
  return `${message}。`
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
      activity: message.activity ?? DEFAULT_PENDING_ACTIVITY,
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
      activity: DEFAULT_PENDING_ACTIVITY,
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
      activity: RESPONDING_ACTIVITY,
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
      activity: RESPONDING_ACTIVITY,
      sources: [],
    },
  ]
}

function updateAssistantActivity(
  messages: ChatMessage[],
  data: ChatMessageStatusData,
): ChatMessage[] {
  const activity = mapActivity(data)
  let found = false
  const nextMessages = messages.map((message) => {
    if (message.id !== data.message_id) {
      return message
    }

    found = true
    return {
      ...message,
      status: 'pending' as const,
      activity,
    }
  })

  if (found) {
    return nextMessages
  }

  return [
    ...messages,
    {
      id: data.message_id,
      role: 'assistant',
      content: '',
      status: 'pending',
      createdAt: new Date().toISOString(),
      activity,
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
      activity: undefined,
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
      activity: undefined,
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
      ? { ...message, status: 'error' as const, activity: undefined }
      : message,
  )
}

function mapActivity(data: ChatMessageStatusData): ChatMessageActivity {
  return {
    phase: data.phase,
    label: data.label,
    toolName: data.tool_name,
  }
}
