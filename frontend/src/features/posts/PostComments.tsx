// 帖子评论区：卡片内按需加载评论，支持排序、发表、回复和评论点赞。

import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { setCommentsFeatured } from '../../api/adminApi'
import { ApiError } from '../../api/client'
import {
  createPostComment,
  fetchPostComments,
  setPostCommentLiked,
} from '../../api/postsApi'
import type {
  PostCommentListResponse,
  PostCommentResponse,
  PostCommentSort,
} from '../../api/types'
import { useAuth } from '../auth/useAuth'
import type { PostViewModel } from './types'

type CommentsState =
  | { status: 'loading'; requestKey: string; items: PostCommentResponse[]; error: null }
  | { status: 'success'; requestKey: string; items: PostCommentResponse[]; error: null }
  | { status: 'error'; requestKey: string; items: PostCommentResponse[]; error: string }

interface PostCommentsProps {
  apiBaseUrl: string
  userId: string  // 读操作用 visitor ID（liked_by_me 判断），非写操作用户
  post: PostViewModel
  onCollapse: () => void
  onCommentCountChange: (postId: string, commentCount: number) => void
}

export function PostComments({
  apiBaseUrl,
  userId,
  post,
  onCollapse,
  onCommentCountChange,
}: PostCommentsProps) {
  const [sort, setSort] = useState<PostCommentSort>('default')
  const [state, setState] = useState<CommentsState>({
    status: 'loading',
    requestKey: '',
    items: [],
    error: null,
  })
  const [draft, setDraft] = useState('')
  const [replyTarget, setReplyTarget] = useState<PostCommentResponse | null>(null)
  const [replyDraft, setReplyDraft] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [collapsedReplies, setCollapsedReplies] = useState<Set<string>>(new Set())
  const { isAdmin, isAuthenticated } = useAuth()

  const requestKey = buildRequestKey(apiBaseUrl, userId, post.postId, sort)

  useEffect(() => {
    let ignore = false

    fetchPostComments(apiBaseUrl, post.postId, { userId, sort })
      .then((response: PostCommentListResponse) => {
        if (!ignore) {
          setState({
            status: 'success',
            requestKey,
            items: response.items,
            error: null,
          })
        }
      })
      .catch((err: unknown) => {
        if (!ignore) {
          setState({
            status: 'error',
            requestKey,
            items: [],
            error: err instanceof ApiError ? err.message : '评论加载失败，请稍后重试。',
          })
        }
      })

    return () => {
      ignore = true
    }
  }, [apiBaseUrl, post.postId, requestKey, sort, userId])

  const renderState: CommentsState =
    state.requestKey === requestKey
      ? state
      : { status: 'loading', requestKey, items: [], error: null }

  const submitComment = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!isAuthenticated) {
      return
    }
    const content = draft.trim()
    if (!content || isSubmitting) {
      return
    }
    setIsSubmitting(true)
    try {
      const next = await createPostComment(apiBaseUrl, post.postId, { content })
      setState((current) => insertTopLevelComment(current, requestKey, next))
      onCommentCountChange(post.postId, next.post_comment_count ?? post.commentCount + 1)
      setDraft('')
    } finally {
      setIsSubmitting(false)
    }
  }

  const submitReply = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!isAuthenticated) {
      return
    }
    if (!replyTarget) {
      return
    }
    const content = replyDraft.trim()
    if (!content || isSubmitting) {
      return
    }
    setIsSubmitting(true)
    try {
      const next = await createPostComment(apiBaseUrl, post.postId, {
        content,
        parentCommentId: replyTarget.comment_id,
      })
      setState((current) => insertReply(current, requestKey, replyTarget.comment_id, next))
      onCommentCountChange(post.postId, next.post_comment_count ?? post.commentCount + 1)
      setReplyTarget(null)
      setReplyDraft('')
    } finally {
      setIsSubmitting(false)
    }
  }

  const toggleCommentLike = async (comment: PostCommentResponse) => {
    if (!isAuthenticated) {
      return
    }
    const next = await setPostCommentLiked(
      apiBaseUrl,
      post.postId,
      comment.comment_id,
      !comment.liked_by_me,
    )
    setState((current) => updateCommentLike(current, next.comment_id, next.like_count, next.liked_by_me))
  }

  const toggleCommentFeatured = async (comment: PostCommentResponse) => {
    const targetFeatured = !comment.featured
    await setCommentsFeatured(apiBaseUrl, [comment.comment_id], targetFeatured)
    setState((current) =>
      updateCommentFeatured(current, comment.comment_id, targetFeatured),
    )
  }

  const handleToggleReplies = (commentId: string) => {
    setCollapsedReplies((prev) => {
      const next = new Set(prev)
      if (next.has(commentId)) {
        next.delete(commentId)
      } else {
        next.add(commentId)
      }
      return next
    })
  }

  const comments = useMemo(() => renderState.items, [renderState.items])

  return (
    <section className="post-comments" aria-label={`评论区：${post.title}`}>
      <div className="post-comments-header">
        <div className="post-comments-tabs" role="tablist" aria-label="评论排序">
          <button
            aria-selected={sort === 'default'}
            className={`post-comments-tab${sort === 'default' ? ' post-comments-tab--active' : ''}`}
            role="tab"
            type="button"
            onClick={() => setSort('default')}
          >
            默认
          </button>
          <button
            aria-selected={sort === 'latest'}
            className={`post-comments-tab${sort === 'latest' ? ' post-comments-tab--active' : ''}`}
            role="tab"
            type="button"
            onClick={() => setSort('latest')}
          >
            最新
          </button>
        </div>
        <button className="post-comments-collapse" type="button" onClick={onCollapse}>
          收起评论
        </button>
      </div>

      <form className="post-comment-form" onSubmit={submitComment}>
        <span className="post-comment-avatar" aria-hidden="true">
          我
        </span>
        <label className="sr-only" htmlFor={`comment-${post.postId}`}>
          写下你的评论
        </label>
        <textarea
          id={`comment-${post.postId}`}
          className="post-comment-input"
          rows={2}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder={isAuthenticated ? '写下你的评论...' : '登录后参与讨论'}
          disabled={!isAuthenticated}
        />
        <button
          className="post-comment-submit"
          disabled={!isAuthenticated || !draft.trim() || isSubmitting}
          type="submit"
        >
          发表评论
        </button>
      </form>

      {renderState.status === 'loading' ? (
        <p className="post-comments-status" role="status">
          评论加载中...
        </p>
      ) : null}

      {renderState.status === 'error' ? (
        <p className="post-comments-status post-comments-status--error" role="alert">
          {renderState.error}
        </p>
      ) : null}

      {renderState.status === 'success' && comments.length === 0 ? (
        <p className="post-comments-status">暂无评论</p>
      ) : null}

      {comments.length > 0 ? (
        <div className="post-comment-list">
          {comments.map((comment) => (
            <CommentItem
              comment={comment}
              key={comment.comment_id}
              onLike={toggleCommentLike}
              onReply={(target) => {
                setReplyTarget(target)
                setReplyDraft('')
              }}
              onToggleFeatured={isAdmin ? toggleCommentFeatured : undefined}
              replyDraft={replyTarget?.comment_id === comment.comment_id ? replyDraft : ''}
              replyTarget={replyTarget}
              setReplyDraft={setReplyDraft}
              submitReply={submitReply}
              isSubmitting={isSubmitting}
              isRepliesCollapsed={collapsedReplies.has(comment.comment_id)}
              onToggleReplies={() => handleToggleReplies(comment.comment_id)}
              isAuthenticated={isAuthenticated}
            />
          ))}
        </div>
      ) : null}
    </section>
  )
}

function CommentItem({
  comment,
  onLike,
  onReply,
  onToggleFeatured,
  replyTarget,
  replyDraft,
  setReplyDraft,
  submitReply,
  isSubmitting,
  isRepliesCollapsed,
  onToggleReplies,
  isAuthenticated,
}: {
  comment: PostCommentResponse
  onLike: (comment: PostCommentResponse) => void
  onReply: (comment: PostCommentResponse) => void
  onToggleFeatured?: (comment: PostCommentResponse) => Promise<void>
  replyTarget: PostCommentResponse | null
  replyDraft: string
  setReplyDraft: (value: string) => void
  submitReply: (event: FormEvent<HTMLFormElement>) => void
  isSubmitting: boolean
  isRepliesCollapsed: boolean
  onToggleReplies: () => void
  isAuthenticated: boolean
}) {
  return (
    <article className="post-comment-item" aria-label={`评论：${comment.author_name}`}>
      <CommentBody
        comment={comment}
        onLike={onLike}
        onReply={onReply}
        onToggleFeatured={onToggleFeatured}
        hasReplies={comment.reply_count > 0}
        isCollapsed={isRepliesCollapsed}
        onToggleReplies={onToggleReplies}
        isAuthenticated={isAuthenticated}
      />
      {replyTarget?.comment_id === comment.comment_id ? (
        <form className="post-comment-form post-comment-form--reply" onSubmit={submitReply}>
          <span className="post-comment-avatar" aria-hidden="true">
            我
          </span>
          <label className="sr-only" htmlFor={`reply-${comment.comment_id}`}>
            回复{comment.author_name}
          </label>
          <textarea
            id={`reply-${comment.comment_id}`}
            className="post-comment-input"
            rows={2}
            value={replyDraft}
            onChange={(event) => setReplyDraft(event.target.value)}
            placeholder={isAuthenticated ? `回复 ${comment.author_name}...` : '登录后参与讨论'}
            disabled={!isAuthenticated}
          />
          <button
            className="post-comment-submit"
            disabled={!isAuthenticated || !replyDraft.trim() || isSubmitting}
            type="submit"
          >
            发表回复
          </button>
        </form>
      ) : null}
      {comment.replies.length > 0 && !isRepliesCollapsed ? (
        <div className="post-comment-replies">
          {comment.replies.map((reply) => (
            <article
              className="post-comment-item post-comment-item--reply"
              aria-label={`回复：${reply.author_name}`}
              key={reply.comment_id}
            >
              <CommentBody
                comment={reply}
                onLike={onLike}
                onReply={() => onReply(comment)}
                onToggleFeatured={onToggleFeatured}
                replyToName={comment.author_name}
                hasReplies={false}
                isAuthenticated={isAuthenticated}
              />
            </article>
          ))}
        </div>
      ) : null}
    </article>
  )
}

function CommentBody({
  comment,
  onLike,
  onReply,
  onToggleFeatured,
  replyToName,
  hasReplies,
  isCollapsed,
  onToggleReplies,
  isAuthenticated,
}: {
  comment: PostCommentResponse
  onLike: (comment: PostCommentResponse) => void
  onReply: (comment: PostCommentResponse) => void
  onToggleFeatured?: (comment: PostCommentResponse) => Promise<void>
  replyToName?: string
  hasReplies: boolean
  isCollapsed?: boolean
  onToggleReplies?: () => void
  isAuthenticated: boolean
}) {
  const likeLabel = isAuthenticated
    ? (comment.liked_by_me
        ? `取消赞评论，当前 ${comment.like_count} 个赞`
        : `赞评论，当前 ${comment.like_count} 个赞`)
    : '登录后可点赞'
  const replyName = replyToName ?? comment.author_name

  return (
    <div
      className={`post-comment-row${comment.featured ? ' post-comment-row--featured' : ''}`}
    >
      <span className="post-comment-avatar" aria-hidden="true">
        {comment.author_name.slice(0, 1)}
      </span>
      <div className="post-comment-content">
        <div className="post-comment-meta">
          <span>{comment.author_name}</span>
          {replyToName ? <span className="post-comment-reply-to">回复 {replyToName}</span> : null}
          {comment.featured ? (
            <span
              className="post-comment-featured-badge"
              title="管理员审核时勾选的精选评论，已置顶并沉淀进知识库"
            >
              ⭐ 精选
            </span>
          ) : null}
        </div>
        <p className="post-comment-text">{comment.content}</p>
        <div className="post-comment-actions">
          <button
            aria-label={likeLabel}
            aria-pressed={isAuthenticated && comment.liked_by_me}
            className={`post-comment-action${comment.liked_by_me ? ' post-comment-action--active' : ''}`}
            type="button"
            onClick={() => onLike(comment)}
            disabled={!isAuthenticated}
          >
            {comment.liked_by_me ? '♥' : '♡'} {comment.like_count}
          </button>
          {/* 折叠/展开切换按钮：仅对有回复的顶级评论显示 */}
          {hasReplies && onToggleReplies ? (
            <button
              aria-label={isCollapsed ? `展开 ${comment.reply_count} 条回复` : `折叠 ${comment.reply_count} 条回复`}
              className={`post-comment-action post-comment-action--toggle${isCollapsed ? ' post-comment-action--collapsed' : ''}`}
              type="button"
              onClick={onToggleReplies}
            >
              💬 {comment.reply_count}
            </button>
          ) : null}
          {/* 回复文字按钮：未登录时禁用并提示 */}
          <button
            aria-label={`回复 ${replyName}`}
            className="post-comment-action post-comment-action--reply"
            type="button"
            onClick={() => onReply(comment)}
            disabled={!isAuthenticated}
          >
            回复
          </button>
          {onToggleFeatured && (
            <button
              aria-label={comment.featured ? '取消精选评论' : '标为精选评论'}
              className={`post-comment-action post-comment-action--admin${comment.featured ? ' post-comment-action--active' : ''}`}
              type="button"
              onClick={() => {
                void onToggleFeatured(comment)
              }}
            >
              {comment.featured ? '⭐ 取消精选' : '☆ 设为精选'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

function buildRequestKey(
  apiBaseUrl: string,
  userId: string,
  postId: string,
  sort: PostCommentSort,
): string {
  return `${apiBaseUrl}|${userId}|${postId}|${sort}`
}

function insertTopLevelComment(
  state: CommentsState,
  requestKey: string,
  comment: PostCommentResponse,
): CommentsState {
  if (state.requestKey !== requestKey || state.status === 'error') {
    return state
  }
  return { status: 'success', requestKey, items: [comment, ...state.items], error: null }
}

function insertReply(
  state: CommentsState,
  requestKey: string,
  parentCommentId: string,
  reply: PostCommentResponse,
): CommentsState {
  if (state.requestKey !== requestKey || state.status === 'error') {
    return state
  }
  return {
    status: 'success',
    requestKey,
    error: null,
    items: state.items.map((comment) =>
      comment.comment_id === parentCommentId
        ? {
            ...comment,
            reply_count: comment.reply_count + 1,
            replies: [reply, ...comment.replies],
          }
        : comment,
    ),
  }
}

function updateCommentLike(
  state: CommentsState,
  commentId: string,
  likeCount: number,
  likedByMe: boolean,
): CommentsState {
  if (state.status !== 'success') {
    return state
  }
  return {
    ...state,
    items: state.items.map((comment) => updateCommentItemLike(comment, commentId, likeCount, likedByMe)),
  }
}

function updateCommentItemLike(
  comment: PostCommentResponse,
  commentId: string,
  likeCount: number,
  likedByMe: boolean,
): PostCommentResponse {
  if (comment.comment_id === commentId) {
    return { ...comment, like_count: likeCount, liked_by_me: likedByMe }
  }
  return {
    ...comment,
    replies: comment.replies.map((reply) =>
      reply.comment_id === commentId
        ? { ...reply, like_count: likeCount, liked_by_me: likedByMe }
        : reply,
    ),
  }
}

function updateCommentFeatured(
  state: CommentsState,
  commentId: string,
  featured: boolean,
): CommentsState {
  if (state.status !== 'success') {
    return state
  }
  return {
    ...state,
    items: state.items.map((comment) => updateCommentItemFeatured(comment, commentId, featured)),
  }
}

function updateCommentItemFeatured(
  comment: PostCommentResponse,
  commentId: string,
  featured: boolean,
): PostCommentResponse {
  if (comment.comment_id === commentId) {
    return { ...comment, featured }
  }
  return {
    ...comment,
    replies: comment.replies.map((reply) =>
      reply.comment_id === commentId ? { ...reply, featured } : reply,
    ),
  }
}
