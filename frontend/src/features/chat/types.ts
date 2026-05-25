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
}
