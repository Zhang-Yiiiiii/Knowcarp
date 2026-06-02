// 后端 HTTP 接口的数据结构，严格对应 Knowcarp docs/api-contract.md（v2）。

/** 检索来源片段。 */
export interface SourceSnippet {
  source_path: string
  file_name: string
  snippet: string
  score: number | null
}

/** 聊天附件元数据。 */
export interface ChatAttachment {
  attachment_id: string
  kind: 'image' | 'pdf' | 'markdown' | 'text' | 'docx'
  mime_type: string
  file_name: string
  file_size: number
  summary: string
  extracted_text: string
  created_at: string
}

export interface AttachmentUploadItem {
  attachment: ChatAttachment
}

export interface AttachmentUploadResponse {
  items: AttachmentUploadItem[]
}

/** 答不上时给出的帖子草稿（可直接发布到帖子板块求助）。 */
export interface ContributionSuggestion {
  title: string
  content: string
  board: string
}

/** AI 是否找到确切证据的判定，驱动「贡献到帖子」卡片。 */
export interface GroundingInfo {
  answer_found: boolean
  top_score: number | null
  contribution_suggestion: ContributionSuggestion | null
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
  grounding?: GroundingInfo | null
}

/** GET /chat/conversations 的单条会话摘要。 */
export interface ConversationSummary {
  conversation_id: string
  user_id: string | null
  knowledge_base_id: string
  title: string
  created_at: string
  updated_at: string
  last_message_at: string
  last_message_preview: string
  message_count: number
}

/** GET /chat/conversations 的响应体。 */
export interface ConversationListResponse {
  items: ConversationSummary[]
}

/** GET /chat/conversations/{conversation_id}/messages 的单条历史消息。 */
export interface ConversationMessage {
  message_id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  parent_message_id?: string | null
  mode?: string | null
  sources: SourceSnippet[]
  attachments: ChatAttachment[]
}

/** GET /chat/conversations/{conversation_id}/messages 的响应体。 */
export interface ConversationMessagesResponse {
  conversation_id: string
  user_id: string | null
  knowledge_base_id: string
  title: string
  created_at: string
  updated_at: string
  messages: ConversationMessage[]
}

export interface ChatConversationStartedData {
  conversation_id: string
  user_message_id: string
  assistant_message_id: string
  knowledge_base_id: string
  mode: string
}

export interface ChatMessageDeltaData {
  conversation_id: string
  message_id: string
  delta: string
}

export type ChatMessagePhase =
  | 'thinking'
  | 'retrieving'
  | 'tool_calling'
  | 'responding'

export interface ChatMessageStatusData {
  conversation_id: string
  message_id: string
  phase: ChatMessagePhase
  label: string
  tool_name?: string
}

export interface ChatStreamErrorData {
  detail: string
}

export interface ChatConversationStartedEvent {
  event: 'conversation.started'
  data: ChatConversationStartedData
}

export interface ChatMessageDeltaEvent {
  event: 'message.delta'
  data: ChatMessageDeltaData
}

export interface ChatMessageStatusEvent {
  event: 'message.status'
  data: ChatMessageStatusData
}

export interface ChatMessageCompletedEvent {
  event: 'message.completed'
  data: ChatResponse
}

export interface ChatStreamErrorEvent {
  event: 'error'
  data: ChatStreamErrorData
}

export type ChatStreamEvent =
  | ChatConversationStartedEvent
  | ChatMessageDeltaEvent
  | ChatMessageStatusEvent
  | ChatMessageCompletedEvent
  | ChatStreamErrorEvent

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
  content?: string | null
  author_name?: string | null
  author_user_id?: string | null
  like_count?: number
  comment_count?: number
  collect_count?: number
  liked_by_me?: boolean
  collected_by_me?: boolean
  created_at?: string | null
  /** 该帖是否有审核入库的知识条目（前端给特殊样式 + 文案）。 */
  ingested?: boolean
}

/** GET /reco/recommendations 的响应体。 */
export interface RecommendationResponse {
  items: RecommendationItem[]
}

/** 点赞 / 取消点赞或收藏 / 取消收藏后的最新互动状态。 */
export interface PostInteractionResponse {
  post_id: string
  like_count: number
  comment_count: number
  collect_count: number
  liked_by_me: boolean
  collected_by_me: boolean
}

/** POST /posts 的请求体。 */
export interface PostCreatePayload {
  title: string
  content: string
  board: string
}

/** 单帖详情和发布成功后的响应体。 */
export interface PostDetailResponse {
  post_id: string
  title: string
  board: string
  content: string
  author_name: string
  author_user_id?: string | null
  created_at: string
  like_count: number
  comment_count: number
  collect_count: number
  liked_by_me: boolean
  collected_by_me: boolean
  /** 该帖是否已审核入库（来自审核流水线）。 */
  ingested?: boolean
}

export type PostEventType = 'impression' | 'read' | 'comment_open' | 'like'

/** POST /posts/events 的响应体。 */
export interface PostEventBatchResponse {
  accepted_count: number
}

export type PostCommentSort = 'default' | 'latest'

/** 帖子评论或一层回复。 */
export interface PostCommentResponse {
  comment_id: string
  post_id: string
  parent_comment_id: string | null
  author_name: string
  content: string
  created_at: string
  like_count: number
  liked_by_me: boolean
  reply_count: number
  replies: PostCommentResponse[]
  post_comment_count?: number | null
  /** admin approve 时勾选的精选评论：前端徽章 + 置顶。 */
  featured?: boolean
}

/** GET /posts/{post_id}/comments 的响应体。 */
export interface PostCommentListResponse {
  post_id: string
  sort: PostCommentSort
  items: PostCommentResponse[]
}

/** 评论点赞 / 取消点赞后的最新状态。 */
export interface PostCommentInteractionResponse {
  comment_id: string
  post_id: string
  like_count: number
  liked_by_me: boolean
}

// ---- 通知 ----

/** 单条通知。 */
export interface NotificationItem {
  id: number
  type: 'like' | 'collect' | 'comment' | 'system'
  title: string
  content: string
  is_read: boolean
  created_at: string
  post_id: string | null
  sender_user_id: number
  sender_name: string | null
}

/** 通知列表分页响应。 */
export interface NotificationListResponse {
  items: NotificationItem[]
  page: number
  page_size: number
}

/** 未读通知数量响应。 */
export interface UnreadCountResponse {
  unread_count: number
}
