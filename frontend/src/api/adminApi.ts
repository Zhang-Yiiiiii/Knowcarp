// 管理员 API 封装：知识条目 CRUD + 审核队列 + 管理登录

import type {
  EntryListResponse,
  KnowledgeEntry,
  PostReviewLogListResponse,
  PostReviewRunResult,
} from '../features/admin/types'
import { apiFetch } from './client'
import { getToken } from '../features/auth/authStore'

interface AdminLoginResponse {
  access_token: string
  token_type: string
}

/** POST /admin/login — 管理员专用登录，不走用户 /auth/login */
export async function adminLoginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<AdminLoginResponse> {
  return apiFetch<AdminLoginResponse>(baseUrl, '/admin/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

function authHeaders(): Record<string, string> {
  const token = getToken()
  if (!token) return {}
  return { Authorization: `Bearer ${token}` }
}

/** 获取条目列表 */
export async function fetchEntries(
  baseUrl: string,
  params?: { status?: string; source?: string; page?: number; page_size?: number },
): Promise<EntryListResponse> {
  const qs = new URLSearchParams()
  if (params?.status) qs.set('status', params.status)
  if (params?.source) qs.set('source', params.source)
  if (params?.page) qs.set('page', String(params.page))
  if (params?.page_size) qs.set('page_size', String(params.page_size))
  const path = `/admin/entries${qs.toString() ? '?' + qs.toString() : ''}`
  return apiFetch<EntryListResponse>(baseUrl, path, { headers: authHeaders() })
}

/** 创建条目 */
export async function createEntry(
  baseUrl: string,
  data: { question: string; answer: string; keywords: string[]; source: string },
): Promise<KnowledgeEntry> {
  return apiFetch<KnowledgeEntry>(baseUrl, '/admin/entries', {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(data),
  })
}

/** 更新条目 */
export async function updateEntry(
  baseUrl: string,
  id: string,
  data: { question?: string; answer?: string; keywords?: string[] },
): Promise<KnowledgeEntry> {
  return apiFetch<KnowledgeEntry>(baseUrl, `/admin/entries/${id}`, {
    method: 'PUT',
    headers: authHeaders(),
    body: JSON.stringify(data),
  })
}

/** 删除条目 */
export async function deleteEntry(baseUrl: string, id: string): Promise<void> {
  await apiFetch(baseUrl, `/admin/entries/${id}`, {
    method: 'DELETE',
    headers: authHeaders(),
  })
}

/** 获取审核队列 */
export async function fetchReviewQueue(
  baseUrl: string,
  page = 1,
  pageSize = 20,
): Promise<EntryListResponse> {
  return fetchEntries(baseUrl, { status: 'pending', page, page_size: pageSize })
}

/** 批准。featured_comment_ids 把这些评论标精选 + 置顶，传空数组等价于不挑。 */
export async function approveEntry(
  baseUrl: string,
  id: string,
  featuredCommentIds: string[] = [],
): Promise<KnowledgeEntry> {
  return apiFetch<KnowledgeEntry>(baseUrl, `/admin/entries/${id}/approve`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ featured_comment_ids: featuredCommentIds }),
  })
}

// ---------- 用户管理 ----------

export interface UserItem {
  id: number
  username: string
  display_name: string
  avatar: string
  role: string
  created_at: string
}

export interface UserListResponse {
  items: UserItem[]
  total: number
  page: number
  page_size: number
}

export async function fetchUsers(
  baseUrl: string,
  params?: { search?: string; status?: string; role?: string; page?: number; page_size?: number },
): Promise<UserListResponse> {
  const qs = new URLSearchParams()
  if (params?.search) qs.set('search', params.search)
  if (params?.status) qs.set('status', params.status)
  if (params?.role) qs.set('role', params.role)
  if (params?.page) qs.set('page', String(params.page))
  if (params?.page_size) qs.set('page_size', String(params.page_size))
  const path = `/admin/users${qs.toString() ? '?' + qs.toString() : ''}`
  return apiFetch<UserListResponse>(baseUrl, path, { headers: authHeaders() })
}

export async function updateUserApi(
  baseUrl: string,
  userId: number,
  data: { role?: string; status?: string; display_name?: string },
): Promise<UserItem> {
  return apiFetch<UserItem>(baseUrl, `/admin/users/${userId}`, {
    method: 'PUT',
    headers: authHeaders(),
    body: JSON.stringify(data),
  })
}

export async function disableUserApi(
  baseUrl: string,
  userId: number,
): Promise<void> {
  await apiFetch(baseUrl, `/admin/users/${userId}`, {
    method: 'DELETE',
    headers: authHeaders(),
  })
}

/** 驳回 */
export async function rejectEntry(
  baseUrl: string,
  id: string,
  reason?: string,
): Promise<KnowledgeEntry> {
  return apiFetch<KnowledgeEntry>(baseUrl, `/admin/entries/${id}/reject`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ reason: reason || null }),
  })
}

/** 手动触发一轮帖子 LLM 审核 */
export async function runPostReview(baseUrl: string): Promise<PostReviewRunResult> {
  return apiFetch<PostReviewRunResult>(baseUrl, '/admin/post-review/run', {
    method: 'POST',
    headers: authHeaders(),
  })
}

/** 获取帖子 LLM 审核记录（含被判无价值的） */
export async function fetchPostReviewLogs(
  baseUrl: string,
  page = 1,
  pageSize = 20,
): Promise<PostReviewLogListResponse> {
  const qs = new URLSearchParams()
  qs.set('page', String(page))
  qs.set('page_size', String(pageSize))
  return apiFetch<PostReviewLogListResponse>(
    baseUrl,
    `/admin/post-review/logs?${qs.toString()}`,
    { headers: authHeaders() },
  )
}
