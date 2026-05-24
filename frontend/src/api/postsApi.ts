// 帖子互动接口封装，供帖子首页卡片、评论区复用。

import { apiFetch } from './client'
import type {
  PostCommentInteractionResponse,
  PostCommentListResponse,
  PostCommentResponse,
  PostCommentSort,
  PostEventBatchResponse,
  PostEventType,
  PostInteractionResponse,
} from './types'

/** 点赞或取消点赞帖子，后端按 userId 做幂等处理。 */
export async function setPostLiked(
  baseUrl: string,
  postId: string,
  userId: string,
  liked: boolean,
): Promise<PostInteractionResponse> {
  const searchParams = new URLSearchParams({ user_id: userId.trim() })
  return apiFetch<PostInteractionResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/like?${searchParams.toString()}`,
    { method: liked ? 'POST' : 'DELETE' },
  )
}

/** 按需读取帖子评论区，默认按点赞优先排序。 */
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

/** 发表主评论或回复主评论。 */
export async function createPostComment(
  baseUrl: string,
  postId: string,
  userId: string,
  payload: { content: string; parentCommentId?: string | null },
): Promise<PostCommentResponse> {
  const searchParams = new URLSearchParams({ user_id: userId.trim() })
  return apiFetch<PostCommentResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/comments?${searchParams.toString()}`,
    {
      method: 'POST',
      body: JSON.stringify({
        content: payload.content,
        parent_comment_id: payload.parentCommentId ?? null,
      }),
    },
  )
}

/** 点赞或取消点赞评论，后端按 userId 做幂等处理。 */
export async function setPostCommentLiked(
  baseUrl: string,
  postId: string,
  commentId: string,
  userId: string,
  liked: boolean,
): Promise<PostCommentInteractionResponse> {
  const searchParams = new URLSearchParams({ user_id: userId.trim() })
  return apiFetch<PostCommentInteractionResponse>(
    baseUrl,
    `/posts/${encodeURIComponent(postId)}/comments/${encodeURIComponent(
      commentId,
    )}/like?${searchParams.toString()}`,
    { method: liked ? 'POST' : 'DELETE' },
  )
}

interface TrackPostEventInput {
  postId: string
  eventType: PostEventType
  scene?: string
  dwellMs?: number | null
}

/** 批量上报帖子曝光、阅读、评论展开和点赞行为，供后端推荐消费。 */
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
