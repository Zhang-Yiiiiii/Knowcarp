// 帖子互动操作区：点赞落库、卡片内评论展开、转发复制列表链接。

import { useEffect, useRef, useState } from 'react'
import { setPostLiked } from '../../api/postsApi'
import { copyTextToClipboard } from '../../utils/clipboard'
import type { PostViewModel } from './types'

interface PostActionsProps {
  apiBaseUrl: string
  userId: string
  post: PostViewModel
  showCollapse?: boolean
  onComment: (post: PostViewModel) => void
  onLikeTracked?: (post: PostViewModel) => void
  onCollapseFullText?: () => void
  onInteractionChange?: (state: {
    postId: string
    likeCount: number
    commentCount: number
    likedByMe: boolean
  }) => void
}

export function PostActions({
  apiBaseUrl,
  userId,
  post,
  showCollapse = false,
  onComment,
  onLikeTracked,
  onCollapseFullText,
  onInteractionChange,
}: PostActionsProps) {
  const [isUpdating, setIsUpdating] = useState(false)
  const [shareMessage, setShareMessage] = useState('')
  const shareMessageTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    return () => {
      if (shareMessageTimerRef.current) {
        clearTimeout(shareMessageTimerRef.current)
      }
    }
  }, [])

  const showTemporaryShareMessage = (message: string) => {
    if (shareMessageTimerRef.current) {
      clearTimeout(shareMessageTimerRef.current)
    }
    setShareMessage(message)
    shareMessageTimerRef.current = setTimeout(() => {
      setShareMessage('')
      shareMessageTimerRef.current = null
    }, 3000)
  }

  const handleLike = async () => {
    if (isUpdating) {
      return
    }
    setIsUpdating(true)
    try {
      const next = await setPostLiked(apiBaseUrl, post.postId, userId, !post.likedByMe)
      onInteractionChange?.({
        postId: next.post_id,
        likeCount: next.like_count,
        commentCount: next.comment_count,
        likedByMe: next.liked_by_me,
      })
      if (next.liked_by_me) {
        onLikeTracked?.(post)
      }
    } finally {
      setIsUpdating(false)
    }
  }

  const handleShare = async () => {
    const url = `${window.location.origin}/posts`
    try {
      await copyTextToClipboard(url)
      showTemporaryShareMessage('✓ 链接复制成功！')
    } catch {
      showTemporaryShareMessage('复制失败')
    }
  }

  return (
    <div
      className="post-actions"
      aria-label={`帖子操作：${post.title}`}
    >
      <button
        aria-pressed={post.likedByMe}
        className={`post-action-button post-action-button--like${
          post.likedByMe ? ' post-action-button--active' : ''
        }`}
        disabled={isUpdating}
        type="button"
        onClick={handleLike}
      >
        {post.likedByMe ? '♥' : '♡'} {post.likeCount}
      </button>
      <button
        aria-expanded={post.commentsExpanded}
        className={`post-action-button post-action-button--comment${
          post.commentsExpanded ? ' post-action-button--active' : ''
        }`}
        type="button"
        onClick={() => onComment(post)}
      >
        💬 {post.commentCount}
      </button>
      <span className="post-actions-right">
        <button
          aria-label="转发"
          className="post-action-button post-action-button--share"
          type="button"
          onClick={handleShare}
        >
          ↗
        </button>
        {showCollapse ? (
          <button
            className="post-action-button post-action-button--collapse"
            type="button"
            onClick={onCollapseFullText}
          >
            收起
          </button>
        ) : null}
      </span>
      {shareMessage ? (
        <span className="post-share-status" role="status">
          {shareMessage}
        </span>
      ) : null}
    </div>
  )
}
