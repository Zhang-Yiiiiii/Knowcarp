// 帖子板块：左侧展示后端推荐信息流，右侧独立加载热点问题榜单。

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchHotQuestions, fetchRecommendations } from '../api/chatApi'
import { ApiError } from '../api/client'
import type { HotQuestionItem, RecommendationItem } from '../api/types'
import { PostActions } from '../features/posts/PostActions'
import { PostComments } from '../features/posts/PostComments'
import { PostModal } from '../features/posts/PostModal'
import type { PostViewModel } from '../features/posts/types'
import { useSettings } from '../features/settings/useSettings'

const HOT_QUESTION_LIMIT = 10
const RECOMMENDATION_LIMIT = 10
const RECOMMENDATION_SCENE = 'feed'

type RecommendationDisplayItem = RecommendationItem

// 推荐接口优先返回作者信息；缺失时前端基于推荐项稳定派生演示帖主。
const BOARD_AUTHOR_NAMES: Record<string, string> = {
  dorm: '宿舍互助员',
  library: '图书馆向导',
  service: '校园跑腿通',
}

const FALLBACK_AUTHOR_NAMES = ['校园观察员', '办事向导', '学习搭子', '生活委员']

type RecommendationState =
  | { status: 'loading'; baseUrl: string; userId: string; items: []; error: null }
  | {
      status: 'success'
      baseUrl: string
      userId: string
      items: RecommendationDisplayItem[]
      error: null
    }
  | { status: 'error'; baseUrl: string; userId: string; items: []; error: string }

type HotQuestionState =
  | { status: 'success'; baseUrl: string; items: HotQuestionItem[]; error: null }
  | { status: 'error'; baseUrl: string; items: HotQuestionItem[]; error: string }

export function PostsPage() {
  const { settings } = useSettings()
  const navigate = useNavigate()
  const [recommendations, setRecommendations] = useState<RecommendationState>({
    status: 'loading',
    baseUrl: settings.apiBaseUrl,
    userId: settings.userId,
    items: [],
    error: null,
  })
  const [hotQuestions, setHotQuestions] = useState<HotQuestionState | null>(null)
  const [activeModal, setActiveModal] = useState<{ type: 'publish' } | null>(null)
  const [expandedCommentPostId, setExpandedCommentPostId] = useState<string | null>(null)
  const [expandedBodyPostId, setExpandedBodyPostId] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    const baseUrl = settings.apiBaseUrl
    const userId = settings.userId

    fetchRecommendations(baseUrl, {
      userId,
      limit: RECOMMENDATION_LIMIT,
      scene: RECOMMENDATION_SCENE,
    })
      .then((response) => {
        if (!ignore) {
          setRecommendations({
            status: 'success',
            baseUrl,
            userId,
            items: response.items,
            error: null,
          })
        }
      })
      .catch((err: unknown) => {
        if (!ignore) {
          setRecommendations({
            status: 'error',
            baseUrl,
            userId,
            items: [],
            error:
              err instanceof ApiError ? err.message : '推荐列表加载失败，请稍后重试。',
          })
        }
      })

    return () => {
      ignore = true
    }
  }, [settings.apiBaseUrl, settings.userId])

  useEffect(() => {
    let ignore = false

    fetchHotQuestions(settings.apiBaseUrl, HOT_QUESTION_LIMIT)
      .then((response) => {
        if (!ignore) {
          setHotQuestions({
            status: 'success',
            baseUrl: settings.apiBaseUrl,
            items: response.items,
            error: null,
          })
        }
      })
      .catch((err: unknown) => {
        if (!ignore) {
          setHotQuestions({
            status: 'error',
            baseUrl: settings.apiBaseUrl,
            items: [],
            error:
              err instanceof ApiError ? err.message : '热搜榜加载失败，请稍后重试。',
          })
        }
      })

    return () => {
      ignore = true
    }
  }, [settings.apiBaseUrl])

  const openQuestionInChat = (question: string) => {
    navigate(`/chat?draft=${encodeURIComponent(question)}`)
  }

  return (
    <section className="page posts-page" aria-label="帖子">
      <header className="page-header posts-page-header">
        <div>
          <h1 className="page-title">帖子</h1>
          <p className="page-subtitle">把高频校园问答沉淀成信息流。</p>
        </div>
        <button
          className="primary-button"
          type="button"
          onClick={() => setActiveModal({ type: 'publish' })}
        >
          发布提问
        </button>
      </header>

      <div className="posts-grid" aria-label="帖子预览">
        <section className="posts-feed-panel" aria-label="推荐帖子信息流">
          <div className="posts-feed-toolbar">
            <div className="posts-tabs" role="tablist" aria-label="帖子排序">
              <button
                aria-selected="true"
                className="posts-tab posts-tab--active"
                role="tab"
                type="button"
              >
                推荐
              </button>
              <button
                aria-disabled="true"
                aria-selected="false"
                className="posts-tab posts-tab--disabled"
                disabled
                role="tab"
                type="button"
              >
                最新
              </button>
            </div>
            <span className="posts-toolbar-note">推荐接口 · 最新暂未开放</span>
          </div>

          <RecommendationList
            apiBaseUrl={settings.apiBaseUrl}
            userId={settings.userId}
            state={recommendations}
            expandedCommentPostId={expandedCommentPostId}
            expandedBodyPostId={expandedBodyPostId}
            onExpandBody={(postId) => setExpandedBodyPostId(postId)}
            onCollapseBody={() => setExpandedBodyPostId(null)}
            onComment={(post) =>
              setExpandedCommentPostId((current) =>
                current === post.postId ? null : post.postId,
              )
            }
            onCollapseComments={() => setExpandedCommentPostId(null)}
            onCommentCountChange={(postId, commentCount) =>
              setRecommendations((current) =>
                updateRecommendationCommentCount(current, postId, commentCount),
              )
            }
            onInteractionChange={(next) =>
              setRecommendations((current) => updateRecommendationInteraction(current, next))
            }
          />
        </section>

        <aside className="posts-side-stack" aria-label="热搜与接口说明">
          <section className="hot-panel" aria-labelledby="hot-ranking-title">
            <div className="hot-panel-heading">
              <h2 className="hot-panel-title" id="hot-ranking-title">
                热搜排行榜
              </h2>
              <span className="hot-panel-badge">Top {HOT_QUESTION_LIMIT}</span>
            </div>
            <HotQuestionList
              apiBaseUrl={settings.apiBaseUrl}
              state={hotQuestions}
              onItemClick={openQuestionInChat}
            />
          </section>
        </aside>
      </div>

      {activeModal?.type === 'publish' ? (
        <PostModal title="发布提问" onClose={() => setActiveModal(null)}>
          <p>发布功能暂未开放。</p>
        </PostModal>
      ) : null}
    </section>
  )
}

function RecommendationList({
  apiBaseUrl,
  userId,
  state,
  expandedCommentPostId,
  expandedBodyPostId,
  onExpandBody,
  onCollapseBody,
  onComment,
  onCollapseComments,
  onCommentCountChange,
  onInteractionChange,
}: {
  apiBaseUrl: string
  userId: string
  state: RecommendationState
  expandedCommentPostId: string | null
  expandedBodyPostId: string | null
  onExpandBody: (postId: string) => void
  onCollapseBody: () => void
  onComment: (post: PostViewModel) => void
  onCollapseComments: () => void
  onCommentCountChange: (postId: string, commentCount: number) => void
  onInteractionChange: (state: {
    postId: string
    likeCount: number
    commentCount: number
    likedByMe: boolean
  }) => void
}) {
  if (state.status === 'loading' || state.baseUrl !== apiBaseUrl || state.userId !== userId) {
    return (
      <p className="post-status" role="status">
        推荐加载中...
      </p>
    )
  }

  if (state.status === 'error') {
    return (
      <p className="post-status post-status--error" role="alert">
        {state.error}
      </p>
    )
  }

  if (state.items.length === 0) {
    return <p className="post-status">暂无推荐帖子</p>
  }

  return (
    <>
      <div className="post-list">
        {state.items.map((item) => {
          const author = getPostAuthor(item)
          const post = toPostViewModel(item, author.name, item.post_id === expandedCommentPostId)
          const bodyExpanded = item.post_id === expandedBodyPostId

          return (
            <article className="post-card" key={item.post_id}>
              <div className="post-card-body">
                <span className="post-avatar" aria-hidden="true">
                  {author.initial}
                </span>
                <div className="post-main">
                  <div className="post-meta">
                    <span className="post-author">{author.name}</span>
                  </div>
                  <h2 className="post-title">
                    {item.title}
                  </h2>
                  <PostSummary
                    content={post.content}
                    expanded={bodyExpanded}
                    onExpand={() => onExpandBody(post.postId)}
                  />
                  <PostActions
                    apiBaseUrl={apiBaseUrl}
                    userId={userId}
                    post={post}
                    variant={bodyExpanded ? 'expanded' : 'inline'}
                    onComment={onComment}
                    onCollapseFullText={bodyExpanded ? onCollapseBody : undefined}
                    onInteractionChange={onInteractionChange}
                  />
                  {post.commentsExpanded ? (
                    <PostComments
                      apiBaseUrl={apiBaseUrl}
                      userId={userId}
                      post={post}
                      onCollapse={onCollapseComments}
                      onCommentCountChange={onCommentCountChange}
                    />
                  ) : null}
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </>
  )
}

function getPostAuthor(item: RecommendationItem): { name: string; initial: string } {
  if (item.author_name?.trim()) {
    const name = item.author_name.trim()
    return { name, initial: name.slice(0, 1) }
  }

  const board = item.board.trim().toLowerCase()
  const fallbackIndex = stableIndex(item.post_id || item.title, FALLBACK_AUTHOR_NAMES.length)
  const name = BOARD_AUTHOR_NAMES[board] ?? FALLBACK_AUTHOR_NAMES[fallbackIndex]

  return {
    name,
    initial: name.slice(0, 1),
  }
}

function toPostViewModel(
  item: RecommendationDisplayItem,
  authorName: string,
  commentsExpanded = false,
): PostViewModel {
  return {
    postId: item.post_id,
    title: item.title,
    board: item.board,
    content: item.content?.trim() || item.reason || '内容暂未提供',
    authorName,
    likeCount: Math.max(0, Math.floor(item.like_count ?? 0)),
    commentCount: Math.max(0, Math.floor(item.comment_count ?? 0)),
    likedByMe: Boolean(item.liked_by_me),
    commentsExpanded,
  }
}

function updateRecommendationInteraction(
  state: RecommendationState,
  next: {
    postId: string
    likeCount: number
    commentCount: number
    likedByMe: boolean
  },
): RecommendationState {
  if (state.status !== 'success') {
    return state
  }

  return {
    ...state,
    items: state.items.map((item) =>
      item.post_id === next.postId
        ? {
            ...item,
            like_count: next.likeCount,
            comment_count: next.commentCount,
            liked_by_me: next.likedByMe,
          }
        : item,
    ),
  }
}

function updateRecommendationCommentCount(
  state: RecommendationState,
  postId: string,
  commentCount: number,
): RecommendationState {
  if (state.status !== 'success') {
    return state
  }

  return {
    ...state,
    items: state.items.map((item) =>
      item.post_id === postId ? { ...item, comment_count: commentCount } : item,
    ),
  }
}

function PostSummary({
  content,
  expanded,
  onExpand,
}: {
  content: string
  expanded: boolean
  onExpand: () => void
}) {
  const shouldClamp = content.length > 54
  const preview = shouldClamp ? `${content.slice(0, 54).trimEnd()}` : content

  if (!shouldClamp || expanded) {
    return <p className="post-summary">{content}</p>
  }

  return (
    <p className="post-summary">
      {preview}
      <button className="post-read-more" type="button" onClick={onExpand}>
        ... 阅读全文
      </button>
    </p>
  )
}

function stableIndex(value: string, size: number): number {
  const total = Array.from(value).reduce((sum, char) => sum + char.charCodeAt(0), 0)
  return size > 0 ? total % size : 0
}

function HotQuestionList({
  apiBaseUrl,
  state,
  onItemClick,
}: {
  apiBaseUrl: string
  state: HotQuestionState | null
  onItemClick: (question: string) => void
}) {
  if (state === null || state.baseUrl !== apiBaseUrl) {
    return (
      <p className="hot-status" role="status">
        热搜加载中...
      </p>
    )
  }

  if (state.status === 'error') {
    return (
      <p className="hot-status hot-status--error" role="alert">
        {state.error}
      </p>
    )
  }

  if (state.items.length === 0) {
    return <p className="hot-status">暂无热搜问题</p>
  }

  return (
    <ol className="hot-list">
      {state.items.map((item, index) => (
        <li className="hot-item" key={`${item.question}-${index}`}>
          <button
            className="hot-button"
            type="button"
            onClick={() => onItemClick(item.question)}
          >
            <span className="hot-rank">{index + 1}</span>
            <span className="hot-question">{item.question}</span>
            <span className="hot-count">{item.count} 次</span>
          </button>
        </li>
      ))}
    </ol>
  )
}
