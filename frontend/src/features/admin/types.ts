// 管理员后台类型定义

export interface KnowledgeEntry {
  id: string
  question: string
  answer: string
  keywords: string[]
  source: 'admin' | 'user_contribution' | 'post_review'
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
