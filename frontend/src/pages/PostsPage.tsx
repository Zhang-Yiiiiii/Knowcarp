// 帖子板块：左侧展示后端推荐信息流，右侧预留推荐关注占位。

import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { fetchRecommendations, type RecommendationSort } from '../api/chatApi'

/** 帖子信息流过滤模式：推荐排序 + 已赞/已收藏过滤。 */
type PostFilterMode = RecommendationSort | 'liked' | 'collected'
import { ApiError } from '../api/client'
import { createPost, deletePost, fetchCollectedPosts, fetchLikedPosts, trackPostEvents } from '../api/postsApi'
import type { PostDetailResponse, RecommendationItem, RecommendationResponse } from '../api/types'
import { PostActions } from '../features/posts/PostActions'
import { PostComments } from '../features/posts/PostComments'
import { PostModal } from '../features/posts/PostModal'
import type { PostViewModel } from '../features/posts/types'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'

const RECOMMENDATION_LIMIT = 10
const RECOMMENDATION_SCENE = 'feed'
const POST_FILTER_LABELS: Record<PostFilterMode, string> = {
  recommended: '推荐接口 · 个性化排序',
  hot: '热门互动 · 按点赞、阅读和评论排序',
  latest: '最新发布 · 按发布时间排序',
  liked: '我赞过的 · 按点赞时间排序',
  collected: '我收藏过的 · 按收藏时间排序',
}

const POST_FILTER_EMPTY_TEXT: Record<PostFilterMode, string> = {
  recommended: '暂无推荐帖子',
  hot: '暂无热门帖子',
  latest: '暂无最新帖子',
  liked: '暂无已赞帖子',
  collected: '暂无已收藏帖子',
}

const POST_FILTER_LOADING_TEXT: Record<PostFilterMode, string> = {
  recommended: '推荐加载中...',
  hot: '热门加载中...',
  latest: '最新加载中...',
  liked: '已赞加载中...',
  collected: '已收藏加载中...',
}
const POST_TITLE_LIMIT = 40
const POST_CONTENT_LIMIT = 1500
const POST_BOARD_OPTIONS = [
  { value: 'general', label: '综合' },
  { value: 'social', label: '互助' },
  { value: 'dorm', label: '宿舍' },
  { value: 'service', label: '服务' },
  { value: 'library', label: '图书馆' },
] as const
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
      sort: PostFilterMode
      items: []
      error: null
    }
  | {
      status: 'success'
      baseUrl: string
      userId: string
      sort: PostFilterMode
      items: RecommendationDisplayItem[]
      error: null
    }
  | {
      status: 'error'
      baseUrl: string
      userId: string
      sort: PostFilterMode
      items: []
      error: string
    }

export function PostsPage() {
  const { settings } = useSettings()
  const { userId: authUserId, isAuthenticated } = useAuth()
  const navigate = useNavigate()
  // 已登录用户用真实 ID，未登录访客用本地生成的 visitor ID
  const effectiveUserId = isAuthenticated && authUserId != null
    ? String(authUserId)
    : settings.userId
  const [searchParams] = useSearchParams()
  // 聊天页贡献卡片发帖后会带 ?highlight=<postId> 跳来：默认切到「最新」流以便定位。
  const highlightId = searchParams.get('highlight')
  // 高亮效果仅持续 3 秒，到期后清理 URL 参数
  useEffect(() => {
    if (!highlightId) return
    const timer = setTimeout(() => {
      navigate('/posts', { replace: true })
    }, 3000)
    return () => clearTimeout(timer)
  }, [highlightId, navigate])
  const [recommendationSort, setRecommendationSort] = useState<PostFilterMode>(
    highlightId ? 'latest' : 'recommended',
  )
  const [showConsumedPosts, setShowConsumedPosts] = useState(true)
  const [recommendations, setRecommendations] = useState<RecommendationState>({
    status: 'loading',
    baseUrl: settings.apiBaseUrl,
    userId: effectiveUserId,
    sort: 'recommended',
    items: [],
    error: null,
  })
  const [activeModal, setActiveModal] = useState<{ type: 'publish' } | null>(null)
  const [openMenuPostId, setOpenMenuPostId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<RecommendationDisplayItem | null>(null)
  const [expandedCommentPostId, setExpandedCommentPostId] = useState<string | null>(null)
  const [expandedBodyPostId, setExpandedBodyPostId] = useState<string | null>(null)

  const addPublishedPost = (post: PostDetailResponse) => {
    const item: RecommendationDisplayItem = {
      post_id: post.post_id,
      title: post.title,
      board: post.board,
      reco_score: 0,
      reason: '刚刚发布',
      content: post.content,
      author_name: post.author_name,
      author_user_id: post.author_user_id,
      like_count: post.like_count,
      comment_count: post.comment_count,
      collect_count: post.collect_count,
      liked_by_me: post.liked_by_me,
      collected_by_me: post.collected_by_me,
      created_at: post.created_at,
    }
    setRecommendations((current) => addRecommendationItem(current, item))
  }

  const removeDeletedPost = (postId: string) => {
    setRecommendations((current) => removeRecommendationItem(current, postId))
    setExpandedBodyPostId((current) => (current === postId ? null : current))
    setExpandedCommentPostId((current) => (current === postId ? null : current))
    setOpenMenuPostId((current) => (current === postId ? null : current))
  }

  useEffect(() => {
    let ignore = false
    const baseUrl = settings.apiBaseUrl
    const userId = effectiveUserId
    const sort = recommendationSort

    const fetchPromise: Promise<RecommendationResponse> =
      sort === 'liked'
        ? fetchLikedPosts(baseUrl)
        : sort === 'collected'
          ? fetchCollectedPosts(baseUrl)
          : fetchRecommendations(baseUrl, {
              userId,
              limit: RECOMMENDATION_LIMIT,
              scene: RECOMMENDATION_SCENE,
              sort,
              disableConsumedFilter:
                sort === 'recommended' && showConsumedPosts,
            })

    fetchPromise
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
              err instanceof ApiError ? err.message : '帖子列表加载失败，请稍后重试。',
          })
        }
      })

    return () => {
      ignore = true
    }
  }, [recommendationSort, settings.apiBaseUrl, effectiveUserId, showConsumedPosts])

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
        {isAuthenticated ? (
          <button
            className="primary-button"
            type="button"
            onClick={() => setActiveModal({ type: 'publish' })}
          >
            发布提问
          </button>
        ) : (
          <button
            className="primary-button"
            type="button"
            onClick={() => navigate('/login')}
          >
            登录后发布
          </button>
        )}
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
                aria-selected={recommendationSort === 'hot'}
                className={`posts-tab${recommendationSort === 'hot' ? ' posts-tab--active' : ''}`}
                onClick={() => setRecommendationSort('hot')}
                role="tab"
                type="button"
              >
                热门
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
              {isAuthenticated ? (
                <>
                  <button
                    aria-selected={recommendationSort === 'liked'}
                    className={`posts-tab${recommendationSort === 'liked' ? ' posts-tab--active' : ''}`}
                    onClick={() => setRecommendationSort('liked')}
                    role="tab"
                    type="button"
                  >
                    赞
                  </button>
                  <button
                    aria-selected={recommendationSort === 'collected'}
                    className={`posts-tab${recommendationSort === 'collected' ? ' posts-tab--active' : ''}`}
                    onClick={() => setRecommendationSort('collected')}
                    role="tab"
                    type="button"
                  >
                    收藏
                  </button>
                </>
              ) : null}
            </div>
            <div className="posts-toolbar-actions">
              <span className="posts-toolbar-note">
                {POST_FILTER_LABELS[recommendationSort]}
              </span>
              <label
                className={`posts-filter-toggle${
                  recommendationSort !== 'recommended' ? ' posts-filter-toggle--disabled' : ''
                }`}
              >
                <span>显示已读/互动过的帖子</span>
                <button
                  aria-checked={showConsumedPosts}
                  aria-label="显示已读/互动过的帖子"
                  className="switch posts-filter-switch"
                  data-checked={showConsumedPosts}
                  disabled={recommendationSort !== 'recommended'}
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
            userId={effectiveUserId}
            sort={recommendationSort}
            state={recommendations}
            highlightId={highlightId}
            expandedCommentPostId={expandedCommentPostId}
            expandedBodyPostId={expandedBodyPostId}
            onExpandBody={(postId) => setExpandedBodyPostId(postId)}
            onTrackPostEvent={(postId, eventType) =>
              void sendPostEvents(settings.apiBaseUrl, effectiveUserId, [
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
            onCollectChange={(next) =>
              setRecommendations((current) => updateRecommendationCollect(current, next))
            }
            openMenuPostId={openMenuPostId}
            onTogglePostMenu={(postId) =>
              setOpenMenuPostId((current) => (current === postId ? null : postId))
            }
            onRequestDelete={(item) => {
              setDeleteTarget(item)
              setOpenMenuPostId(null)
            }}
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
        <PublishPostPanel
          apiBaseUrl={settings.apiBaseUrl}
          onClose={() => setActiveModal(null)}
          onPublished={(post) => {
            addPublishedPost(post)
            setActiveModal(null)
          }}
        />
      ) : null}
      {deleteTarget ? (
        <DeletePostDialog
          apiBaseUrl={settings.apiBaseUrl}
          item={deleteTarget}
          onClose={() => setDeleteTarget(null)}
          onDeleted={(postId) => {
            removeDeletedPost(postId)
            setDeleteTarget(null)
          }}
        />
      ) : null}
    </section>
  )
}

function RecommendationList({
  apiBaseUrl,
  userId,
  sort,
  state,
  highlightId,
  expandedCommentPostId,
  expandedBodyPostId,
  onExpandBody,
  onTrackPostEvent,
  onCollapseBody,
  onComment,
  onCollapseComments,
  onCommentCountChange,
  onInteractionChange,
  onCollectChange,
  openMenuPostId,
  onTogglePostMenu,
  onRequestDelete,
}: {
  apiBaseUrl: string
  userId: string  // 仅用于状态比较（检测用户切换），不传给子组件
  sort: PostFilterMode
  state: RecommendationState
  highlightId: string | null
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
  onCollectChange?: (state: {
    postId: string
    collectCount: number
    collectedByMe: boolean
  }) => void
  openMenuPostId: string | null
  onTogglePostMenu: (postId: string) => void
  onRequestDelete: (item: RecommendationDisplayItem) => void
}) {
  const highlightRef = useRef<HTMLElement | null>(null)
  // 列表加载完成后把被高亮的帖子滚动到视口中央。
  useEffect(() => {
    if (highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [state, highlightId])

  if (
    state.status === 'loading' ||
    state.baseUrl !== apiBaseUrl ||
    state.userId !== userId ||
    state.sort !== sort
  ) {
    return (
      <p className="post-status" role="status">
        {POST_FILTER_LOADING_TEXT[sort]}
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
    return <p className="post-status">{POST_FILTER_EMPTY_TEXT[sort]}</p>
  }

  return (
    <>
      <div className="post-list">
        {state.items.map((item) => {
          const author = getPostAuthor(item)
          const post = toPostViewModel(item, author.name, item.post_id === expandedCommentPostId)
          const bodyExpanded = item.post_id === expandedBodyPostId
          const publishedDate = formatPostPublishedDate(item.created_at)
          const ownedByMe = isPostOwnedByUser(item, userId)

          return (
            <article
              aria-label={`帖子：${item.title}`}
              className={
                'post-card' +
                (item.post_id === highlightId ? ' post-card--highlight' : '') +
                (item.ingested ? ' post-card--ingested' : '')
              }
              key={item.post_id}
              ref={item.post_id === highlightId ? highlightRef : null}
            >
              {item.ingested ? (
                <div className="post-card-ingested-banner" title="该帖经管理员审核后已沉淀到知识库">
                  ✨ 这个帖子已贡献有价值的信息，已收录到知识库
                </div>
              ) : null}
              <div className="post-card-body">
                <span className="post-avatar" aria-hidden="true">
                  {author.initial}
                </span>
                <div className="post-main">
                  <div className="post-meta">
                    <span className="post-meta-left">
                      <span className="post-author">{author.name}</span>
                      {ownedByMe ? <span className="post-owner-badge">我发布的</span> : null}
                      {publishedDate ? (
                        <span className="post-published-date">{publishedDate}</span>
                      ) : null}
                    </span>
                    {ownedByMe ? (
                      <span className="post-menu-shell">
                        <button
                          aria-expanded={openMenuPostId === item.post_id}
                          aria-label={`更多操作：${item.title}`}
                          className="post-more-button"
                          onClick={() => onTogglePostMenu(item.post_id)}
                          type="button"
                        >
                          ⋯
                        </button>
                        {openMenuPostId === item.post_id ? (
                          <span className="post-card-menu" role="menu">
                            <button
                              className="post-card-menu-item post-card-menu-item--danger"
                              onClick={() => onRequestDelete(item)}
                              role="menuitem"
                              type="button"
                            >
                              删除这条帖子
                            </button>
                          </span>
                        ) : null}
                      </span>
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
                    onCollectChange={onCollectChange}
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

function PublishPostPanel({
  apiBaseUrl,
  onClose,
  onPublished,
}: {
  apiBaseUrl: string
  onClose: () => void
  onPublished: (post: PostDetailResponse) => void
}) {
  const [board, setBoard] = useState<(typeof POST_BOARD_OPTIONS)[number]['value']>('general')
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [status, setStatus] = useState<'idle' | 'submitting'>('idle')
  const [error, setError] = useState<string | null>(null)
  const safeTitle = title.trim()
  const safeContent = content.trim()
  const canSubmit =
    safeTitle.length > 0 &&
    safeTitle.length <= POST_TITLE_LIMIT &&
    safeContent.length > 0 &&
    safeContent.length <= POST_CONTENT_LIMIT &&
    status !== 'submitting'

  const submitPost = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canSubmit) {
      return
    }
    setStatus('submitting')
    setError(null)
    try {
      const post = await createPost(apiBaseUrl, {
        board,
        title: safeTitle,
        content: safeContent,
      })
      onPublished(post)
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : '发布失败，请稍后重试。')
    } finally {
      setStatus('idle')
    }
  }

  return (
    <div className="post-publish-backdrop">
      <section aria-label="发布提问" aria-modal="true" className="post-publish-panel" role="dialog">
        <header className="post-publish-header">
          <div>
            <h2>发布提问</h2>
            <p>把问题说清楚，帖子会进入最新信息流。</p>
          </div>
          <button
            aria-label="关闭发布提问"
            className="post-modal-close"
            onClick={onClose}
            type="button"
          >
            ×
          </button>
        </header>
        <form className="post-publish-form" onSubmit={submitPost}>
          <fieldset className="post-board-field">
            <legend>选择板块</legend>
            <div className="post-board-options">
              {POST_BOARD_OPTIONS.map((option) => (
                <label
                  className={`post-board-option${board === option.value ? ' post-board-option--active' : ''}`}
                  key={option.value}
                >
                  <input
                    checked={board === option.value}
                    name="post-board"
                    onChange={() => setBoard(option.value)}
                    type="radio"
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </div>
          </fieldset>

          <label className="post-publish-field">
            <span>标题</span>
            <input
              aria-label="帖子标题"
              maxLength={POST_TITLE_LIMIT}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="一句话说清楚问题"
              type="text"
              value={title}
            />
            <span className="post-publish-count">{title.length} / {POST_TITLE_LIMIT}</span>
          </label>

          <label className="post-publish-field">
            <span>正文</span>
            <textarea
              aria-label="帖子正文"
              maxLength={POST_CONTENT_LIMIT}
              onChange={(event) => setContent(event.target.value)}
              placeholder="补充地点、时间、限制条件"
              value={content}
            />
            <span className="post-publish-count">{content.length} / {POST_CONTENT_LIMIT}</span>
          </label>

          {error ? (
            <p className="post-publish-error" role="alert">
              {error}
            </p>
          ) : null}

          <div className="post-publish-actions">
            <button className="secondary-button" onClick={onClose} type="button">
              取消
            </button>
            <button className="primary-button" disabled={!canSubmit} type="submit">
              {status === 'submitting' ? '发布中...' : '发布'}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}

function DeletePostDialog({
  apiBaseUrl,
  item,
  onClose,
  onDeleted,
}: {
  apiBaseUrl: string
  item: RecommendationDisplayItem
  onClose: () => void
  onDeleted: (postId: string) => void
}) {
  const [status, setStatus] = useState<'idle' | 'submitting'>('idle')
  const [error, setError] = useState<string | null>(null)

  const confirmDelete = async () => {
    setStatus('submitting')
    setError(null)
    try {
      await deletePost(apiBaseUrl, item.post_id)
      onDeleted(item.post_id)
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : '删除失败，请稍后重试。')
      setStatus('idle')
    }
  }

  return (
    <PostModal title="确认删除帖子" onClose={onClose}>
      <p className="post-delete-copy">删除后，这条帖子及其评论、点赞会从信息流移除。</p>
      {error ? (
        <p className="post-comments-status post-comments-status--error" role="alert">
          {error}
        </p>
      ) : null}
      <div className="post-delete-actions">
        <button className="secondary-button" onClick={onClose} type="button">
          取消
        </button>
        <button
          className="danger-button"
          disabled={status === 'submitting'}
          onClick={confirmDelete}
          type="button"
        >
          {status === 'submitting' ? '删除中...' : '确认删除'}
        </button>
      </div>
    </PostModal>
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
    collectCount: Math.max(0, Math.floor(item.collect_count ?? 0)),
    likedByMe: Boolean(item.liked_by_me),
    collectedByMe: Boolean(item.collected_by_me),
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

function updateRecommendationCollect(
  state: RecommendationState,
  next: {
    postId: string
    collectCount: number
    collectedByMe: boolean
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
            collect_count: next.collectCount,
            collected_by_me: next.collectedByMe,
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

function addRecommendationItem(
  state: RecommendationState,
  item: RecommendationDisplayItem,
): RecommendationState {
  if (state.status !== 'success') {
    return state
  }
  return {
    ...state,
    items: [item, ...state.items.filter((current) => current.post_id !== item.post_id)],
  }
}

function removeRecommendationItem(state: RecommendationState, postId: string): RecommendationState {
  if (state.status !== 'success') {
    return state
  }
  return {
    ...state,
    items: state.items.filter((item) => item.post_id !== postId),
  }
}

function isPostOwnedByUser(item: RecommendationDisplayItem, userId: string): boolean {
  const safeUserId = userId.trim()
  return Boolean(safeUserId && item.author_user_id?.trim() === safeUserId)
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
