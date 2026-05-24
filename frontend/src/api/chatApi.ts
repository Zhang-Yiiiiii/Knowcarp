// 聊天相关后端接口的调用入口。

import type {
  ChatResponse,
  HealthResponse,
  HotQuestionResponse,
  RecommendationResponse,
} from './types'
import { apiFetch } from './client'

export type RecommendationSort = 'recommended' | 'hot' | 'latest'

/** 发送一条用户消息所需的参数。 */
export interface SendMessageParams {
  baseUrl: string
  content: string
  conversationId?: string | null
  userId?: string | null
  messageId?: string | null
}

/** 调用 POST /chat/messages，发送一条用户消息并获取 assistant 回复。 */
export async function sendMessage(params: SendMessageParams): Promise<ChatResponse> {
  return apiFetch<ChatResponse>(params.baseUrl, '/chat/messages', {
    method: 'POST',
    body: JSON.stringify({
      conversation_id: params.conversationId ?? null,
      user_id: params.userId ?? null,
      message: {
        message_id: params.messageId ?? null,
        role: 'user',
        content: params.content,
      },
      stream: false,
      knowledge_base_id: null,
    }),
  })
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
