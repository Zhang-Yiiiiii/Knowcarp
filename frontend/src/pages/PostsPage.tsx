// 帖子板块：左侧展示后端推荐信息流，右侧预留推荐关注占位。

import { useEffect, useState } from 'react'
import { fetchRecommendations, type RecommendationSort } from '../api/chatApi'
import { ApiError } from '../api/client'
import { trackPostEvents } from '../api/postsApi'
import type { RecommendationItem } from '../api/types'
import { PostActions } from '../features/posts/PostActions'
import { PostComments } from '../features/posts/PostComments'
import { PostModal } from '../features/posts/PostModal'
import type { PostViewModel } from '../features/posts/types'
import { useSettings } from '../features/settings/useSettings'

const RECOMMENDATION_LIMIT = 10
const RECOMMENDATION_SCENE = 'feed'
const RECOMMENDATION_SORT_LABELS: Record<RecommendationSort, string> = {
  recommended: '推荐接口 · 个性化排序',
  latest: '最新发布 · 按发布时间排序',
}
const POST_DATE_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

type RecommendationDisplayItem = RecommendationItem

// 推荐接口优先返回作者信息；缺失时前端基于推荐项稳定派生演示帖主。
const BOARD_AUTHOR_NAMES: Record<string, string> = {
  dorm: '宿舍互助员',
  library: '图书馆向导',
  service: '校园跑腿通',
}

const FALLBACK_AUTHOR_NAMES = ['校园观察员', '办事向导', '学习搭子', '生活委员']

type RecommendationState =
  | {
      status: 'loading'
      baseUrl: string
      userId: string
      sort: RecommendationSort
      items: []
      error: null
    }
  | {
      status: 'success'
      baseUrl: string
      userId: string
      sort: RecommendationSort
      items: RecommendationDisplayItem[]
      error: null
    }
  | {
      status: 'error'
      baseUrl: string
      userId: string
      sort: RecommendationSort
      items: []
      error: string
    }

export function PostsPage() {
  const { settings } = useSettings()
  const [recommendationSort, setRecommendationSort] =
    useState<RecommendationSort>('recommended')
  const [showConsumedPosts, setShowConsumedPosts] = useState(false)
  const [recommendations, setRecommendations] = useState<RecommendationState>({
    status: 'loading',
    baseUrl: settings.apiBaseUrl,
    userId: settings.userId,
    sort: 'recommended',
    items: [],
    error: null,
  })
  const [activeModal, setActiveModal] = useState<{ type: 'publish' } | null>(null)
  const [expandedCommentPostId, setExpandedCommentPostId] = useState<string | null>(null)
  const [expandedBodyPostId, setExpandedBodyPostId] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    const baseUrl = settings.apiBaseUrl
    const userId = settings.userId
    const sort = recommendationSort

    fetchRecommendations(baseUrl, {
      userId,
      limit: RECOMMENDATION_LIMIT,
      scene: RECOMMENDATION_SCENE,
      sort,
      disableConsumedFilter: sort === 'recommended' && showConsumedPosts,
    })
      .then((response) => {
        if (!ignore) {
          setRecommendations({
            status: 'success',
            baseUrl,
            userId,
            sort,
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
            sort,
            items: [],
            error:
              err instanceof ApiError ? err.message : '推荐列表加载失败，请稍后重试。',
          })
        }
      })

    return () => {
      ignore = true
    }
  }, [recommendationSort, settings.apiBaseUrl, settings.userId, showConsumedPosts])

  useEffect(() => {
    if (recommendations.status !== 'success' || recommendations.items.length === 0) {
      return
    }
    void sendPostEvents(
      recommendations.baseUrl,
      recommendations.userId,
      recommendations.items.map((item) => ({
        postId: item.post_id,
        eventType: 'impression',
      })),
    )
  }, [recommendations])

  return (
    <section className="page posts-page" aria-label="帖子">
      <header className="page-header posts-page-header">
        <div>
          <h1 className="page-title">帖子</h1>
          <p className="page-subtitle">答案就在这鲤</p>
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
                aria-selected={recommendationSort === 'recommended'}
                className={`posts-tab${recommendationSort === 'recommended' ? ' posts-tab--active' : ''}`}
                onClick={() => setRecommendationSort('recommended')}
                role="tab"
                type="button"
              >
                推荐
              </button>
              <button
                aria-selected={recommendationSort === 'latest'}
                className={`posts-tab${recommendationSort === 'latest' ? ' posts-tab--active' : ''}`}
                onClick={() => setRecommendationSort('latest')}
                role="tab"
                type="button"
              >
                最新
              </button>
            </div>
            <div className="posts-toolbar-actions">
              <span className="posts-toolbar-note">
                {RECOMMENDATION_SORT_LABELS[recommendationSort]}
              </span>
              <label
                className={`posts-filter-toggle${
                  recommendationSort === 'latest' ? ' posts-filter-toggle--disabled' : ''
                }`}
              >
                <span>显示已读/互动过的帖子</span>
                <button
                  aria-checked={showConsumedPosts}
                  aria-label="显示已读/互动过的帖子"
                  className="switch posts-filter-switch"
                  data-checked={showConsumedPosts}
                  disabled={recommendationSort === 'latest'}
                  onClick={() => setShowConsumedPosts((current) => !current)}
                  role="switch"
                  type="button"
                >
                  <span className="switch-knob" />
                </button>
              </label>
            </div>
          </div>

          <RecommendationList
            apiBaseUrl={settings.apiBaseUrl}
            userId={settings.userId}
            sort={recommendationSort}
            state={recommendations}
            expandedCommentPostId={expandedCommentPostId}
            expandedBodyPostId={expandedBodyPostId}
            onExpandBody={(postId) => setExpandedBodyPostId(postId)}
            onTrackPostEvent={(postId, eventType) =>
              void sendPostEvents(settings.apiBaseUrl, settings.userId, [
                { postId, eventType },
              ])
            }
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

        <aside className="posts-side-stack" aria-label="推荐关注">
          <section className="hot-panel" aria-labelledby="follow-recommendation-title">
            <div className="hot-panel-heading">
              <h2 className="hot-panel-title" id="follow-recommendation-title">
                推荐关注
              </h2>
              <span className="hot-panel-badge">即将上线</span>
            </div>
            <FollowRecommendationPlaceholder />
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
  sort,
  state,
  expandedCommentPostId,
  expandedBodyPostId,
  onExpandBody,
  onTrackPostEvent,
  onCollapseBody,
  onComment,
  onCollapseComments,
  onCommentCountChange,
  onInteractionChange,
}: {
  apiBaseUrl: string
  userId: string
  sort: RecommendationSort
  state: RecommendationState
  expandedCommentPostId: string | null
  expandedBodyPostId: string | null
  onExpandBody: (postId: string) => void
  onTrackPostEvent: (
    postId: string,
    eventType: 'impression' | 'read' | 'comment_open' | 'like',
  ) => void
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
  if (
    state.status === 'loading' ||
    state.baseUrl !== apiBaseUrl ||
    state.userId !== userId ||
    state.sort !== sort
  ) {
    return (
      <p className="post-status" role="status">
        {sort === 'latest' ? '最新加载中...' : '推荐加载中...'}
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
    return <p className="post-status">{sort === 'latest' ? '暂无最新帖子' : '暂无推荐帖子'}</p>
  }

  return (
    <>
      <div className="post-list">
        {state.items.map((item) => {
          const author = getPostAuthor(item)
          const post = toPostViewModel(item, author.name, item.post_id === expandedCommentPostId)
          const bodyExpanded = item.post_id === expandedBodyPostId
          const publishedDate = formatPostPublishedDate(item.created_at)

          return (
            <article className="post-card" key={item.post_id}>
              <div className="post-card-body">
                <span className="post-avatar" aria-hidden="true">
                  {author.initial}
                </span>
                <div className="post-main">
                  <div className="post-meta">
                    <span className="post-author">{author.name}</span>
                    {publishedDate ? (
                      <span className="post-published-date">{publishedDate}</span>
                    ) : null}
                  </div>
                  <h2 className="post-title">
                    {item.title}
                  </h2>
                  <PostSummary
                    content={post.content}
                    expanded={bodyExpanded}
                    onExpand={() => {
                      onExpandBody(post.postId)
                      onTrackPostEvent(post.postId, 'read')
                    }}
                  />
                  <PostActions
                    apiBaseUrl={apiBaseUrl}
                    userId={userId}
                    post={post}
                    showCollapse={bodyExpanded}
                    onComment={(nextPost) => {
                      onComment(nextPost)
                      if (!nextPost.commentsExpanded) {
                        onTrackPostEvent(nextPost.postId, 'comment_open')
                      }
                    }}
                    onLikeTracked={(nextPost) => onTrackPostEvent(nextPost.postId, 'like')}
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

function sendPostEvents(
  apiBaseUrl: string,
  userId: string,
  events: {
    postId: string
    eventType: 'impression' | 'read' | 'comment_open' | 'like'
  }[],
) {
  const safeUserId = userId.trim()
  if (!safeUserId || events.length === 0) {
    return Promise.resolve()
  }
  return trackPostEvents(
    apiBaseUrl,
    safeUserId,
    events.map((event) => ({
      postId: event.postId,
      eventType: event.eventType,
      scene: RECOMMENDATION_SCENE,
    })),
  ).catch(() => undefined)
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

function formatPostPublishedDate(value: string | null | undefined): string | null {
  if (!value) {
    return null
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return null
  }

  return POST_DATE_FORMATTER.format(date)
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

function FollowRecommendationPlaceholder() {
  return (
    <p className="hot-status">
      推荐关注功能暂未开放。
    </p>
  )
}
