// 管理员后台类型定义

export interface KnowledgeEntry {
  id: string
  question: string
  answer: string
  keywords: string[]
  source: 'admin' | 'user_contribution' | 'post_review' | string
  status: 'approved' | 'pending' | 'rejected'
  reviewed_by: string | null
  reviewed_at: string | null
  reject_reason: string | null
  created_by: string | null
  created_at: string
  updated_at: string
}

export interface EntryListResponse {
  items: KnowledgeEntry[]
  total: number
  page: number
  page_size: number
}

export interface EntryFormData {
  question: string
  answer: string
  keywords: string
}

// 帖子 LLM 审核记录（后台可见的审核轨迹）
export interface PostReviewLog {
  id: string
  post_id: string
  reviewed_at: string
  comment_count: number
  verdict: 'valuable' | 'not_valuable'
  reason: string
  draft_title: string | null
  draft_content: string | null
  draft_board: string | null
  knowledge_entry_id: string | null
  ingested: boolean
  /** 对应 knowledge_entries.status：用于面板显示真实「待审批 / 已驳回 / 已入库」。 */
  entry_status: 'pending' | 'approved' | 'rejected' | null
  /** 本轮 LLM 实际看了哪些评论的 comment_id。 */
  reviewed_comment_ids: string[]
  /** LLM 综合答案时采纳的评论 id。 */
  supporting_comment_ids: string[]
  /** LLM 判为噪音/无关的评论 id。 */
  ignored_comment_ids: string[]
}

export interface PostReviewLogListResponse {
  items: PostReviewLog[]
  total: number
  page: number
  page_size: number
}

export interface PostReviewRunResult {
  scanned: number
  reviewed: number
  valuable: number
}
