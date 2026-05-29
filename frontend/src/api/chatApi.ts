// 聊天相关后端接口的调用入口。

import type {
  AttachmentUploadResponse,
  ChatMessagePhase,
  ChatResponse,
  ChatStreamEvent,
  ConversationListResponse,
  ConversationMessagesResponse,
  HealthResponse,
  HotQuestionResponse,
  RecommendationResponse,
} from './types'
import { ApiError, apiFetch, buildApiUrl, streamApiFetch } from './client'

export type RecommendationSort = 'recommended' | 'hot' | 'latest'

/** 发送一条用户消息所需的参数。 */
export interface SendMessageParams {
  baseUrl: string
  content: string
  conversationId?: string | null
  userId?: string | null
  messageId?: string | null
  attachmentIds?: string[]
}

export interface SendMessageStreamParams extends SendMessageParams {
  onEvent: (event: ChatStreamEvent) => void | Promise<void>
}

export interface FetchConversationsParams {
  userId?: string | null
  limit?: number
  query?: string | null
}

export interface FetchConversationMessagesParams {
  userId?: string | null
}

export interface DeleteConversationParams {
  userId?: string | null
}

export interface UploadAttachmentsParams {
  baseUrl: string
  files: File[]
  userId?: string | null
}

export function buildChatAttachmentContentUrl(
  baseUrl: string,
  attachmentId: string,
  userId?: string | null,
): string {
  const url = new URL(
    buildApiUrl(
      baseUrl,
      `/chat/attachments/${encodeURIComponent(attachmentId)}/content`,
    ),
  )
  const normalizedUserId = userId?.trim()
  if (normalizedUserId) {
    url.searchParams.set('user_id', normalizedUserId)
  }
  return url.toString()
}

/** 调用 POST /chat/attachments，上传一组聊天附件。 */
export async function uploadAttachments(
  params: UploadAttachmentsParams,
): Promise<AttachmentUploadResponse> {
  const formData = new FormData()
  for (const file of params.files) {
    formData.append('files', file)
  }
  const userId = params.userId?.trim()
  if (userId) {
    formData.append('user_id', userId)
  }

  return apiFetch<AttachmentUploadResponse>(params.baseUrl, '/chat/attachments', {
    method: 'POST',
    body: formData,
  })
}

/** 调用 POST /chat/messages，发送一条用户消息并获取 assistant 回复。 */
export async function sendMessage(params: SendMessageParams): Promise<ChatResponse> {
  return apiFetch<ChatResponse>(params.baseUrl, '/chat/messages', {
    method: 'POST',
    body: JSON.stringify(buildSendMessagePayload(params, false)),
  })
}

/** 调用 POST /chat/messages/stream，按 SSE 事件流逐步接收 assistant 回复。 */
export async function sendMessageStream(
  params: SendMessageStreamParams,
): Promise<void> {
  await streamApiFetch(
    params.baseUrl,
    '/chat/messages/stream',
    async (rawEvent) => {
      const event = parseChatStreamEvent(rawEvent.event, rawEvent.data)
      if (event === null) {
        return
      }

      await params.onEvent(event)
      if (event.event === 'error') {
        throw new ApiError(0, event.data.detail)
      }
    },
    {
      method: 'POST',
      body: JSON.stringify(buildSendMessagePayload(params, true)),
    },
  )
}

/** 调用 GET /chat/conversations，读取会话历史列表。 */
export async function fetchConversations(
  baseUrl: string,
  params: FetchConversationsParams = {},
): Promise<ConversationListResponse> {
  const searchParams = new URLSearchParams()
  const userId = params.userId?.trim()
  const limit = Math.min(100, Math.max(1, Math.floor(params.limit ?? 20)))
  const query = params.query?.trim()

  if (userId) {
    searchParams.set('user_id', userId)
  }
  searchParams.set('limit', String(limit))
  if (query) {
    searchParams.set('q', query)
  }

  return apiFetch<ConversationListResponse>(
    baseUrl,
    `/chat/conversations?${searchParams.toString()}`,
    { method: 'GET' },
  )
}

/** 调用 GET /chat/conversations/{conversation_id}/messages，读取完整会话消息。 */
export async function fetchConversationMessages(
  baseUrl: string,
  conversationId: string,
  params: FetchConversationMessagesParams = {},
): Promise<ConversationMessagesResponse> {
  const searchParams = new URLSearchParams()
  const userId = params.userId?.trim()
  if (userId) {
    searchParams.set('user_id', userId)
  }
  const suffix = searchParams.size > 0 ? `?${searchParams.toString()}` : ''

  return apiFetch<ConversationMessagesResponse>(
    baseUrl,
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages${suffix}`,
    { method: 'GET' },
  )
}

/** 调用 DELETE /chat/conversations/{conversation_id}，删除指定会话。 */
export async function deleteConversation(
  baseUrl: string,
  conversationId: string,
  params: DeleteConversationParams = {},
): Promise<void> {
  const searchParams = new URLSearchParams()
  const userId = params.userId?.trim()
  if (userId) {
    searchParams.set('user_id', userId)
  }
  const suffix = searchParams.size > 0 ? `?${searchParams.toString()}` : ''

  await apiFetch<void>(
    baseUrl,
    `/chat/conversations/${encodeURIComponent(conversationId)}${suffix}`,
    { method: 'DELETE' },
  )
}

/** 调用 GET /health，用于设置页测试后端连通性。 */
export async function fetchHealth(baseUrl: string): Promise<HealthResponse> {
  return apiFetch<HealthResponse>(baseUrl, '/health', { method: 'GET' })
}

/** 调用 GET /qa/hot-questions，读取问答日志统计出的热点问题。 */
export async function fetchHotQuestions(
  baseUrl: string,
  limit = 10,
): Promise<HotQuestionResponse> {
  const safeLimit = Math.max(1, Math.floor(limit))
  return apiFetch<HotQuestionResponse>(
    baseUrl,
    `/qa/hot-questions?limit=${encodeURIComponent(String(safeLimit))}`,
    { method: 'GET' },
  )
}


/** 推荐信息流请求参数。 */
export interface FetchRecommendationsParams {
  userId?: string | null
  limit?: number
  scene?: string
  sort?: RecommendationSort
  disableConsumedFilter?: boolean
}

/** 调用 GET /reco/recommendations，读取帖子推荐信息流。 */
export async function fetchRecommendations(
  baseUrl: string,
  params: FetchRecommendationsParams = {},
): Promise<RecommendationResponse> {
  const searchParams = new URLSearchParams()
  const userId = params.userId?.trim()
  const limit = Math.min(50, Math.max(1, Math.floor(params.limit ?? 10)))
  const scene = params.scene?.trim() || 'feed'
  const sort = params.sort ?? 'recommended'

  if (userId) {
    searchParams.set('user_id', userId)
  }
  searchParams.set('limit', String(limit))
  searchParams.set('scene', scene)
  searchParams.set('sort', sort)
  if (params.disableConsumedFilter) {
    searchParams.set('disable_consumed_filter', 'true')
  }

  return apiFetch<RecommendationResponse>(
    baseUrl,
    `/reco/recommendations?${searchParams.toString()}`,
    { method: 'GET' },
  )
}

function buildSendMessagePayload(
  params: SendMessageParams,
  stream: boolean,
) {
  const message: Record<string, unknown> = {
    message_id: params.messageId ?? null,
    role: 'user' as const,
    content: params.content,
  }
  if (params.attachmentIds && params.attachmentIds.length > 0) {
    message.attachments = params.attachmentIds.map((attachmentId) => ({
      attachment_id: attachmentId,
    }))
  }

  return {
    conversation_id: params.conversationId ?? null,
    user_id: params.userId ?? null,
    message,
    stream,
    knowledge_base_id: null,
  }
}

function parseChatStreamEvent(
  eventName: string,
  rawData: string,
): ChatStreamEvent | null {
  const data = parseJsonRecord(rawData)

  if (eventName === 'conversation.started') {
    return {
      event: 'conversation.started',
      data: {
        conversation_id: readString(data, 'conversation_id'),
        user_message_id: readString(data, 'user_message_id'),
        assistant_message_id: readString(data, 'assistant_message_id'),
        knowledge_base_id: readString(data, 'knowledge_base_id'),
        mode: readString(data, 'mode'),
      },
    }
  }

  if (eventName === 'message.delta') {
    return {
      event: 'message.delta',
      data: {
        conversation_id: readString(data, 'conversation_id'),
        message_id: readString(data, 'message_id'),
        delta: readString(data, 'delta'),
      },
    }
  }

  if (eventName === 'message.status') {
    return {
      event: 'message.status',
      data: {
        conversation_id: readString(data, 'conversation_id'),
        message_id: readString(data, 'message_id'),
        phase: readChatMessagePhase(data, 'phase'),
        label: readString(data, 'label'),
        tool_name: readOptionalString(data, 'tool_name'),
      },
    }
  }

  if (eventName === 'message.completed') {
    return {
      event: 'message.completed',
      data: data as unknown as ChatResponse,
    }
  }

  if (eventName === 'error') {
    return {
      event: 'error',
      data: {
        detail: readString(data, 'detail'),
      },
    }
  }

  return null
}

function parseJsonRecord(rawData: string): Record<string, unknown> {
  try {
    const parsed = JSON.parse(rawData) as unknown
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>
    }
  } catch {
    throw new ApiError(0, '流式响应格式异常，无法解析。')
  }

  throw new ApiError(0, '流式响应格式异常，无法解析。')
}

function readString(record: Record<string, unknown>, key: string): string {
  const value = record[key]
  if (typeof value === 'string') {
    return value
  }

  throw new ApiError(0, '流式响应缺少必要字段，无法继续解析。')
}

function readOptionalString(
  record: Record<string, unknown>,
  key: string,
): string | undefined {
  const value = record[key]
  if (value === undefined) {
    return undefined
  }
  if (typeof value === 'string') {
    return value
  }

  throw new ApiError(0, '流式响应字段类型异常，无法继续解析。')
}

function readChatMessagePhase(
  record: Record<string, unknown>,
  key: string,
): ChatMessagePhase {
  const value = readString(record, key)
  if (
    value === 'thinking' ||
    value === 'retrieving' ||
    value === 'tool_calling' ||
    value === 'responding'
  ) {
    return value
  }

  throw new ApiError(0, '流式响应状态值异常，无法继续解析。')
}
