// 后端 HTTP 接口的数据结构，严格对应 Knowcarp docs/api-contract.md（v2）。

/** 检索来源片段。 */
export interface SourceSnippet {
  source_path: string
  file_name: string
  snippet: string
  score: number | null
}

/** 同步聊天接口返回的 assistant 消息。 */
export interface ChatResponseMessage {
  message_id: string
  role: 'assistant'
  content: string
  created_at: string
  parent_message_id: string
}

/** POST /chat/messages 的响应体。 */
export interface ChatResponse {
  conversation_id: string
  message: ChatResponseMessage
  mode: string
  knowledge_base_id: string
  sources: SourceSnippet[]
  finish_reason: string
}

/** GET /health 的响应体。 */
export interface HealthResponse {
  status: string
  environment: string
}

/** GET /qa/hot-questions 的单条热点问题。 */
export interface HotQuestionItem {
  question: string
  count: number
}

/** GET /qa/hot-questions 的响应体。 */
export interface HotQuestionResponse {
  items: HotQuestionItem[]
}

/** GET /reco/recommendations 的单条推荐帖子。 */
export interface RecommendationItem {
  post_id: string
  title: string
  board: string
  reco_score: number
  reason: string | null
}

/** GET /reco/recommendations 的响应体。 */
export interface RecommendationResponse {
  items: RecommendationItem[]
}
