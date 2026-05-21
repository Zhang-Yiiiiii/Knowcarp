// 聊天相关后端接口的调用入口。

import type { ChatResponse, HealthResponse } from './types'
import { apiFetch } from './client'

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
