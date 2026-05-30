// 聊天板块的前端数据结构。

export type MessageRole = 'user' | 'assistant'
export type MessageActivityPhase =
  | 'thinking'
  | 'retrieving'
  | 'tool_calling'
  | 'responding'

export interface ChatMessageActivity {
  phase: MessageActivityPhase
  label: string
  toolName?: string
}

/** 回答所依据的知识库来源片段。 */
export interface ChatSource {
  fileName: string
  snippet: string
  score: number | null
}

/** 用户上传到聊天中的附件。 */
export interface ChatAttachment {
  id: string
  kind: 'image' | 'pdf' | 'markdown' | 'text' | 'docx'
  mimeType: string
  fileName: string
  fileSize: number
  summary: string
  extractedText: string
  createdAt: string
  contentUrl?: string
}

/** 答不上时 AI 给出的帖子草稿。 */
export interface ContributionSuggestion {
  title: string
  content: string
  board: string
}

/** AI 是否找到确切证据；answerFound 为 false 时携带可发布的求助草稿。 */
export interface ChatGrounding {
  answerFound: boolean
  topScore: number | null
  contributionSuggestion: ContributionSuggestion | null
}

/** 左侧会话边栏展示的一条历史会话摘要。 */
export interface ChatConversationSummary {
  id: string
  title: string
  preview: string
  createdAt: string
  updatedAt: string
  lastMessageAt: string
  messageCount: number
}

/** 聊天界面上展示的一条消息。 */
export interface ChatMessage {
  id: string
  role: MessageRole
  content: string
  /** sent：已完成；pending：发送中；error：发送失败。 */
  status: 'sent' | 'pending' | 'error'
  createdAt: string
  /** 回答模式：rag+llm（智能回答）/ retrieval-only（检索结果）。 */
  mode?: string
  /** assistant 当前处于的流式阶段。 */
  activity?: ChatMessageActivity
  /** assistant 回答引用的知识库来源。 */
  sources?: ChatSource[]
  /** 本条消息附带的用户附件。 */
  attachments?: ChatAttachment[]
  /** 证据判定；answerFound 为 false 时可引导用户把问题贡献到帖子板块。 */
  grounding?: ChatGrounding
}
