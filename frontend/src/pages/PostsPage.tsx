// 帖子板块：左侧展示后端推荐信息流，右侧独立加载热点问题榜单。

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchHotQuestions, fetchRecommendations } from '../api/chatApi'
import { ApiError } from '../api/client'
import type { HotQuestionItem, RecommendationItem } from '../api/types'
import { useSettings } from '../features/settings/useSettings'

const HOT_QUESTION_LIMIT = 10
const RECOMMENDATION_LIMIT = 10
const RECOMMENDATION_SCENE = 'feed'

// 推荐接口暂不返回作者信息，前端基于推荐项稳定派生演示帖主。
const BOARD_AUTHOR_NAMES: Record<string, string> = {
  dorm: '宿舍互助员',
  library: '图书馆向导',
  service: '校园跑腿通',
}

const FALLBACK_AUTHOR_NAMES = ['校园观察员', '办事向导', '学习搭子', '生活委员']

const DEMO_RECOMMENDATIONS: RecommendationItem[] = [
  {
    post_id: 'demo-service-print',
    title: '校园跑腿和打印材料怎么更省时间？',
    board: 'service',
    reco_score: 0.91,
    reason: '演示数据：根据办事、打印、跑腿等校园生活场景推荐',
  },
  {
    post_id: 'demo-library-seat',
    title: '期末周图书馆座位预约和离馆提醒汇总',
    board: 'library',
    reco_score: 0.88,
    reason: '演示数据：近期学习场景热度较高',
  },
  {
    post_id: 'demo-dorm-repair',
    title: '宿舍水电报修入口和处理时段整理',
    board: 'dorm',
    reco_score: 0.84,
    reason: '演示数据：与后勤服务问题相关',
  },
]

type RecommendationState =
  | { status: 'loading'; baseUrl: string; userId: string; items: []; error: null }
  | {
      status: 'success'
      baseUrl: string
      userId: string
      items: RecommendationItem[]
      error: null
      isDemo: false
    }
  | {
      status: 'demo'
      baseUrl: string
      userId: string
      items: RecommendationItem[]
      error: string
      isDemo: true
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
  const [selectedPost, setSelectedPost] = useState<{
    baseUrl: string
    userId: string
    title: string
  } | null>(null)
  const [hotQuestions, setHotQuestions] = useState<HotQuestionState | null>(null)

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
            isDemo: false,
          })
        }
      })
      .catch((err: unknown) => {
        if (!ignore) {
          setRecommendations({
            status: 'demo',
            baseUrl,
            userId,
            items: DEMO_RECOMMENDATIONS,
            error:
              err instanceof ApiError ? err.message : '推荐列表加载失败，请稍后重试。',
            isDemo: true,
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
          <p className="page-subtitle">把高频校园问答沉淀成可浏览的信息流。</p>
        </div>
        <button className="primary-button" type="button">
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

          {selectedPost?.baseUrl === settings.apiBaseUrl &&
          selectedPost.userId === settings.userId ? (
            <p className="post-detail-placeholder" role="status">
              帖子详情暂未开放：{selectedPost.title}
            </p>
          ) : null}

          <RecommendationList
            apiBaseUrl={settings.apiBaseUrl}
            userId={settings.userId}
            state={recommendations}
            onItemClick={(item) =>
              setSelectedPost({
                baseUrl: settings.apiBaseUrl,
                userId: settings.userId,
                title: item.title,
              })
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
    </section>
  )
}

function RecommendationList({
  apiBaseUrl,
  userId,
  state,
  onItemClick,
}: {
  apiBaseUrl: string
  userId: string
  state: RecommendationState
  onItemClick: (item: RecommendationItem) => void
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
      {state.status === 'demo' ? (
        <div className="post-demo-notice" role="note">
          <strong>当前为演示推荐数据</strong>
          <span>{state.error}</span>
        </div>
      ) : null}
      <div className="post-list">
        {state.items.map((item) => {
          const author = getPostAuthor(item)

          return (
            <article className="post-card" key={item.post_id}>
              <button
                className="post-card-button"
                type="button"
                onClick={() => onItemClick(item)}
              >
                <span className="post-avatar" aria-hidden="true">
                  {author.initial}
                </span>
                <div className="post-main">
                  <div className="post-meta">
                    <span className="post-author">{author.name}</span>
                  </div>
                  <h2 className="post-title">{item.title}</h2>
                  <p className="post-summary">{item.reason || '推荐理由暂未提供'}</p>
                </div>
              </button>
            </article>
          )
        })}
      </div>
    </>
  )
}

function getPostAuthor(item: RecommendationItem): { name: string; initial: string } {
  const board = item.board.trim().toLowerCase()
  const fallbackIndex = stableIndex(item.post_id || item.title, FALLBACK_AUTHOR_NAMES.length)
  const name = BOARD_AUTHOR_NAMES[board] ?? FALLBACK_AUTHOR_NAMES[fallbackIndex]

  return {
    name,
    initial: name.slice(0, 1),
  }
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
