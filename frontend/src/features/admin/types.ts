// 管理员后台类型定义

export interface KnowledgeEntry {
  id: string
  question: string
  answer: string
  keywords: string[]
  source: 'admin' | 'user_contribution'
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
