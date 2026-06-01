// 管理员 API 封装：知识条目 CRUD + 审核队列 + 管理登录

import type {
  EntryListResponse,
  KnowledgeEntry,
  PostReviewLog,
  PostReviewLogListResponse,
  PostReviewRunResult,
  PostReviewStatus,
  ReviewCandidateListResponse,
} from '../features/admin/types'
import { ApiError, apiFetch } from './client'
import type { User } from '../features/auth/authStore'
import { getToken } from '../features/auth/authStore'

interface RawAdminLoginResponse {
  access_token: string
  token_type: string
  refresh_token: string
  user: {
    id: number
    username: string
    display_name: string
    avatar: string
    role: 'user' | 'admin'
    created_at: string
  }
}

export interface AdminLoginResponse {
  access_token: string
  token_type: string
  refresh_token: string
  user: User
}

/** POST /admin/login — 管理员专用登录，不走用户 /auth/login */
export async function adminLoginApi(
  baseUrl: string,
  username: string,
  password: string,
): Promise<AdminLoginResponse> {
  const raw = await apiFetch<RawAdminLoginResponse>(baseUrl, '/admin/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  return {
    access_token: raw.access_token,
    token_type: raw.token_type,
    refresh_token: raw.refresh_token,
    user: {
      id: raw.user.id,
      username: raw.user.username,
      displayName: raw.user.display_name ?? '',
      avatar: raw.user.avatar ?? '',
      role: raw.user.role,
      createdAt: raw.user.created_at ?? '',
    },
  }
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

/** 按 entry_id 单查最近一条审核记录（避开 logs 池 pageSize 上限）。 */
export async function fetchPostReviewLogByEntry(
  baseUrl: string,
  entryId: string,
): Promise<PostReviewLog | null> {
  try {
    return await apiFetch<PostReviewLog>(
      baseUrl,
      `/admin/post-review/logs/by-entry/${encodeURIComponent(entryId)}`,
      { headers: authHeaders() },
    )
  } catch (err) {
    // 没关联审核记录时后端返回 404；admin 手动新增 entry 没 review log，正常情况
    if (err instanceof ApiError && err.status === 404) return null
    throw err
  }
}

/** 后台审核流水线运行时状态。 */
export async function fetchPostReviewStatus(
  baseUrl: string,
): Promise<PostReviewStatus> {
  return apiFetch<PostReviewStatus>(baseUrl, '/admin/post-review/status', {
    headers: authHeaders(),
  })
}

/** 审核工作区数据源：所有待审候选 + 完整上下文（原帖 / 评论原文 / 草稿 / 理由）。 */
export async function fetchReviewCandidates(
  baseUrl: string,
): Promise<ReviewCandidateListResponse> {
  return apiFetch<ReviewCandidateListResponse>(baseUrl, '/admin/post-review/candidates', {
    headers: authHeaders(),
  })
}

/** 批量设置精选评论（标 / 取消标）。 */
export async function setCommentsFeatured(
  baseUrl: string,
  commentIds: string[],
  featured: boolean,
): Promise<{ affected: number }> {
  return apiFetch<{ affected: number }>(baseUrl, '/admin/comments/feature', {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ comment_ids: commentIds, featured }),
  })
}
