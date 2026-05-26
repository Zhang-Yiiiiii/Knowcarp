// 「贡献到帖子」小卡片：当 AI 没在知识库找到答案时，引导用户把问题发到帖子板块求助。
// 流程：愿意 → createPost → 本地登记待回答帖 → 提示有新回复会提醒 → 倒计时后新标签页跳转到该帖。

import { useEffect, useState } from 'react'
import { createPost } from '../../api/postsApi'
import { ApiError } from '../../api/client'
import type { ContributionSuggestion } from '../chat/types'
import { recordPendingPost } from './pendingPosts'

const BOARD_LABELS: Record<string, string> = {
  general: '综合',
  social: '互助',
  dorm: '宿舍',
  service: '服务',
  library: '图书馆',
}

const DEFAULT_REDIRECT_MS = 3000

type CardStatus = 'idle' | 'submitting' | 'published' | 'error'

export interface ContributionCardProps {
  apiBaseUrl: string
  userId: string
  suggestion: ContributionSuggestion
  onDismiss: () => void
  /** 跳转实现，默认新标签页打开；测试可注入。 */
  openPost?: (url: string) => void
  /** 发布成功到自动跳转的等待毫秒数。 */
  redirectDelayMs?: number
}

function buildPostUrl(postId: string): string {
  return `/posts?highlight=${encodeURIComponent(postId)}`
}

function defaultOpenPost(url: string): void {
  window.open(url, '_blank', 'noopener,noreferrer')
}

export function ContributionCard({
  apiBaseUrl,
  userId,
  suggestion,
  onDismiss,
  openPost = defaultOpenPost,
  redirectDelayMs = DEFAULT_REDIRECT_MS,
}: ContributionCardProps) {
  const [status, setStatus] = useState<CardStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const [publishedPostId, setPublishedPostId] = useState<string | null>(null)
  const [secondsLeft, setSecondsLeft] = useState(Math.ceil(redirectDelayMs / 1000))

  // 发布成功后启动倒计时并自动跳转到对应帖子。
  useEffect(() => {
    if (status !== 'published' || !publishedPostId) {
      return
    }
    const url = buildPostUrl(publishedPostId)
    const tick = window.setInterval(() => {
      setSecondsLeft((current) => (current > 0 ? current - 1 : 0))
    }, 1000)
    const timer = window.setTimeout(() => openPost(url), redirectDelayMs)
    return () => {
      window.clearInterval(tick)
      window.clearTimeout(timer)
    }
  }, [status, publishedPostId, redirectDelayMs, openPost])

  const handlePublish = async () => {
    setStatus('submitting')
    setError(null)
    try {
      const post = await createPost(apiBaseUrl, userId, {
        title: suggestion.title,
        content: suggestion.content,
        board: suggestion.board,
      })
      recordPendingPost({
        postId: post.post_id,
        userId,
        title: post.title,
        commentCount: post.comment_count,
        createdAt: post.created_at,
      })
      setPublishedPostId(post.post_id)
      setStatus('published')
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : '发布失败，请稍后重试。')
      setStatus('error')
    }
  }

  const boardLabel = BOARD_LABELS[suggestion.board] ?? suggestion.board

  if (status === 'published' && publishedPostId) {
    const url = buildPostUrl(publishedPostId)
    return (
      <aside className="contribution-card contribution-card--success" role="status">
        <div className="contribution-card-emoji" aria-hidden="true">🎏</div>
        <div className="contribution-card-body">
          <p className="contribution-card-title">发布成功啦！</p>
          <p className="contribution-card-text">
            这条问题有新回复时我们会提醒你～{secondsLeft} 秒后自动带你去看看。
          </p>
          <div className="contribution-card-actions">
            <button
              className="primary-button"
              type="button"
              onClick={() => openPost(url)}
            >
              立即查看
            </button>
            <button className="ghost-button" type="button" onClick={onDismiss}>
              留在聊天
            </button>
          </div>
        </div>
      </aside>
    )
  }

  return (
    <aside className="contribution-card" aria-label="把问题发到帖子板块">
      <div className="contribution-card-emoji" aria-hidden="true">🐟</div>
      <div className="contribution-card-body">
        <p className="contribution-card-title">这个问题知识库里还没有答案</p>
        <p className="contribution-card-text">
          要不要把它发到「帖子」板块，让了解情况的同学帮你解答？
        </p>

        <div className="contribution-card-preview">
          <span className="contribution-card-board">{boardLabel}</span>
          <p className="contribution-card-preview-title">{suggestion.title}</p>
          <p className="contribution-card-preview-content">{suggestion.content}</p>
        </div>

        {status === 'error' && error ? (
          <p className="contribution-card-error" role="alert">
            {error}
          </p>
        ) : null}

        <div className="contribution-card-actions">
          <button
            className="primary-button"
            type="button"
            disabled={status === 'submitting'}
            onClick={handlePublish}
          >
            {status === 'submitting'
              ? '发布中...'
              : status === 'error'
                ? '重试发布'
                : '愿意，帮我发布'}
          </button>
          <button
            className="ghost-button"
            type="button"
            disabled={status === 'submitting'}
            onClick={onDismiss}
          >
            先不用了
          </button>
        </div>
      </div>
    </aside>
  )
}
