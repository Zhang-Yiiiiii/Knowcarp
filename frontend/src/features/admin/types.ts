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

/** 帖子 LLM 审核流水线的运行时状态（GET /admin/post-review/status）。 */
export interface PostReviewStatus {
  running: boolean
  last_run_at: string | null
  last_summary: PostReviewRunResult | null
  last_error: string | null
  interval_seconds: number
  /** LLM_API_KEY 是否配好：未配则定时任务不启动、手动 run 也会失败。 */
  llm_configured: boolean
}

/** 审核工作区里展示的一条评论原文。 */
export interface CandidateComment {
  comment_id: string
  author_name: string
  content: string
  like_count: number
  featured: boolean
}

/** 审核工作区的一条待审候选——做决策所需的完整上下文。 */
export interface ReviewCandidate {
  entry_id: string
  question: string
  answer: string
  reason: string
  reviewed_at: string
  post_id: string
  post_title: string | null
  post_content: string | null
  post_missing: boolean
  supporting_comments: CandidateComment[]
  ignored_comments: CandidateComment[]
}

export interface ReviewCandidateListResponse {
  items: ReviewCandidate[]
  total: number
}
