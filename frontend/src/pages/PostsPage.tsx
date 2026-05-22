// 帖子板块：展示静态信息流预览，并对接后端热点问题榜单。

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchHotQuestions } from '../api/chatApi'
import { ApiError } from '../api/client'
import type { HotQuestionItem } from '../api/types'
import { useSettings } from '../features/settings/useSettings'

const HOT_QUESTION_LIMIT = 10

const PREVIEW_POSTS = [
  {
    id: 'library-hours',
    badge: '图',
    tone: 'orange',
    author: '图书馆答疑组',
    meta: '2 小时前 · 推荐指数 96',
    title: '图书馆借阅区晚上几点关门？自习区还能继续待吗？',
    summary:
      '汇总借阅区、自习区、预约座位和夜间离馆规则，适合期末周临时查开放时间。',
    tags: ['图书馆', '开放时间', '期末周'],
    stats: ['浏览 2,418', '评论 36', '赞 128'],
  },
  {
    id: 'dorm-repair',
    badge: '修',
    tone: 'green',
    author: '宿舍生活助手',
    meta: '今天 09:20 · 推荐指数 91',
    title: '宿舍报修怎么申请？水电和门锁问题走哪个入口？',
    summary:
      '整理线上报修入口、常见材料和处理时段，避免在多个群聊里重复确认流程。',
    tags: ['宿舍', '报修', '生活服务'],
    stats: ['浏览 1,886', '评论 24', '赞 95'],
  },
]

type HotQuestionState =
  | { status: 'success'; baseUrl: string; items: HotQuestionItem[]; error: null }
  | { status: 'error'; baseUrl: string; items: HotQuestionItem[]; error: string }

export function PostsPage() {
  const { settings } = useSettings()
  const navigate = useNavigate()
  const [hotQuestions, setHotQuestions] = useState<HotQuestionState | null>(null)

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
        <section className="posts-feed-panel" aria-label="推荐帖子预览">
          <div className="posts-feed-toolbar">
            <div className="posts-tabs" role="tablist" aria-label="帖子排序">
              <button className="posts-tab posts-tab--active" type="button">
                推荐
              </button>
              <button className="posts-tab" type="button">
                最新
              </button>
            </div>
            <span className="posts-toolbar-note">静态预览 · 待帖子接口接入</span>
          </div>

          <div className="post-list">
            {PREVIEW_POSTS.map((post) => (
              <article className="post-card" key={post.id}>
                <span className={`post-avatar post-avatar--${post.tone}`} aria-hidden="true">
                  {post.badge}
                </span>
                <div className="post-main">
                  <div className="post-meta">
                    <span className="post-author">{post.author}</span>
                    <span>{post.meta}</span>
                  </div>
                  <h2 className="post-title">{post.title}</h2>
                  <p className="post-summary">{post.summary}</p>
                  <div className="post-tags">
                    {post.tags.map((tag) => (
                      <span className="post-tag" key={tag}>
                        {tag}
                      </span>
                    ))}
                  </div>
                  <div className="post-stats">
                    {post.stats.map((stat) => (
                      <span key={stat}>{stat}</span>
                    ))}
                  </div>
                </div>
              </article>
            ))}
          </div>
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
