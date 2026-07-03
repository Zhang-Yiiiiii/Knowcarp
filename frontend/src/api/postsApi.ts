// 帖子互动接口封装，供帖子首页卡片、评论区复用。
// 写操作（点赞/评论/发帖/删帖）使用 JWT Bearer token，读操作和埋点保留 visitor ID。

import { getToken } from '../features/auth/authStore'
import { apiFetch } from './client'
import type {
  PostCommentInteractionResponse,
  PostCommentListResponse,
  PostCommentResponse,
  PostCommentSort,
  PostCreatePayload,
  PostDetailResponse,
  PostEventBatchResponse,
  PostEventType,
  PostInteractionResponse,
  RecommendationResponse,
} from './types'

/** 为写操作构造带 Authorization header 的 RequestInit。 */
function authInit(init?: RequestInit): RequestInit {
  const token = getToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init?.headers as Record<string, string> | undefined ?? {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  return { ...init, headers }
}

/** 发布一条帖子（需认证）。 */
export async function createPost(
  baseUrl: string,
  payload: PostCreatePayload,
): Promise<PostDetailResponse> {
  return apiFetch<PostDetailResponse>(baseUrl, '/posts', {
    method: 'POST',
    ...authInit({ body: JSON.stringify(payload) }),
  })
}

/** 删除当前用户自己发布的帖子（需认证）。 */
export async function deletePost(
  baseUrl: string,
  postId: string,
): Promise<void> {
  await apiFetch<void>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}`,
    { method: 'DELETE', ...authInit() },
  )
}

/** 点赞或取消点赞帖子，后端按当前用户做幂等处理（需认证）。 */
export async function setPostLiked(
  baseUrl: string,
  postId: string,
  liked: boolean,
): Promise<PostInteractionResponse> {
  return apiFetch<PostInteractionResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/like`,
    { method: liked ? 'POST' : 'DELETE', ...authInit() },
  )
}

/** 收藏 / 取消收藏后的服务端确认状态。 */
export interface CollectToggleResponse {
  ok: boolean
  collect_count: number
  collected_by_me: boolean
}

/** 收藏或取消收藏帖子（需认证）。 */
export async function setPostCollected(
  baseUrl: string,
  postId: string,
  collected: boolean,
): Promise<CollectToggleResponse> {
  return apiFetch<CollectToggleResponse>(
    baseUrl,
    `/collect/${encodeURIComponent(postId)}`,
    { method: collected ? 'POST' : 'DELETE', ...authInit() },
  )
}

/** 按需读取帖子评论区（可选认证，用于 liked_by_me 判断）。 */
export async function fetchPostComments(
  baseUrl: string,
  postId: string,
  options: { userId?: string | null; sort?: PostCommentSort } = {},
): Promise<PostCommentListResponse> {
  const searchParams = new URLSearchParams()
  const safeUserId = options.userId?.trim()
  if (safeUserId) {
    searchParams.set('user_id', safeUserId)
  }
  if (options.sort) {
    searchParams.set('sort', options.sort)
  }
  const query = searchParams.toString()
  return apiFetch<PostCommentListResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/comments${query ? `?${query}` : ''}`,
    { method: 'GET' },
  )
}

/** 发表主评论或回复主评论（需认证）。 */
export async function createPostComment(
  baseUrl: string,
  postId: string,
  payload: { content: string; parentCommentId?: string | null },
): Promise<PostCommentResponse> {
  return apiFetch<PostCommentResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/comments`,
    {
      method: 'POST',
      ...authInit({
        body: JSON.stringify({
          content: payload.content,
          parent_comment_id: payload.parentCommentId ?? null,
        }),
      }),
    },
  )
}

/** 点赞或取消点赞评论（需认证）。 */
export async function setPostCommentLiked(
  baseUrl: string,
  postId: string,
  commentId: string,
  liked: boolean,
): Promise<PostCommentInteractionResponse> {
  return apiFetch<PostCommentInteractionResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/comments/${encodeURIComponent(
      commentId,
    )}/like`,
    { method: liked ? 'POST' : 'DELETE', ...authInit() },
  )
}

interface TrackPostEventInput {
  postId: string
  eventType: PostEventType
  scene?: string
  dwellMs?: number | null
}

/** 批量上报帖子曝光、阅读、评论展开和点赞行为，供后端推荐消费。
 *  保留 visitor ID 传参，不迁移到 JWT（行为埋点继续支持游客）。 */
export async function trackPostEvents(
  baseUrl: string,
  userId: string,
  events: TrackPostEventInput[],
): Promise<PostEventBatchResponse> {
  const safeUserId = userId.trim()
  const payload = events.map((event) => ({
    post_id: event.postId,
    event_type: event.eventType,
    scene: event.scene?.trim() || 'feed',
    dwell_ms: event.dwellMs ?? null,
  }))
  const searchParams = new URLSearchParams({ user_id: safeUserId })
  return apiFetch<PostEventBatchResponse>(
    baseUrl,
    `/posts/events?${searchParams.toString()}`,
    {
      method: 'POST',
      body: JSON.stringify({ events: payload }),
    },
  )
}

/** 获取当前用户点赞过的帖子列表（需认证，按点赞时间倒序）。 */
export async function fetchLikedPosts(
  baseUrl: string,
  page = 1,
  pageSize = 20,
): Promise<RecommendationResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiFetch<RecommendationResponse>(
    baseUrl,
    `/posts/liked?${params.toString()}`,
    { method: 'GET', ...authInit() },
  )
}

/** 获取当前用户收藏的帖子列表（需认证，按收藏时间倒序，返回完整详情）。 */
export async function fetchCollectedPosts(
  baseUrl: string,
  page = 1,
  pageSize = 20,
): Promise<RecommendationResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiFetch<RecommendationResponse>(
    baseUrl,
    `/collect/collections?${params.toString()}`,
    { method: 'GET', ...authInit() },
  )
}

/** 获取当前用户自己发布的帖子列表（需认证，按创建时间倒序）。 */
export async function fetchMyPosts(
  baseUrl: string,
  page = 1,
  pageSize = 20,
): Promise<RecommendationResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiFetch<RecommendationResponse>(
    baseUrl,
    `/posts/mine?${params.toString()}`,
    { method: 'GET', ...authInit() },
  )
}
