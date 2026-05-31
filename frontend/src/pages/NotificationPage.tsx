// 消息中心页面：左侧消息列表（带类型筛选）+ 右侧推荐关注占位。
// 布局参考 PostsPage 双列网格模式，点击消息标已读并跳转原帖。

import { useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { useNotifications } from '../features/notifications/useNotifications'
import type { NotificationTab } from '../features/notifications/types'

/** 格式化相对时间。 */
function formatRelativeTime(isoStr: string): string {
  const diff = Date.now() - new Date(isoStr).getTime()
  const mins = Math.floor(diff / 60000)
  const hrs = Math.floor(diff / 3600000)
  const days = Math.floor(diff / 86400000)

  if (mins < 1) return '刚刚'
  if (mins < 60) return `${mins}分钟前`
  if (hrs < 24) return `${hrs}小时前`
  if (days < 7) return `${days}天前`
  if (days < 30) return `${Math.floor(days / 7)}周前`
  return `${Math.floor(days / 30)}个月前`
}

const TAB_OPTIONS: { key: NotificationTab; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'like', label: '赞' },
  { key: 'collect', label: '收藏' },
  { key: 'comment', label: '评论' },
]

/** 通知类型对应的小图标（内联 SVG）。 */
function NotifTypeIcon({ type }: { type: string }) {
  switch (type) {
    case 'like':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="16" height="16">
          <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3H14z" />
          <path d="M7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3" />
        </svg>
      )
    case 'collect':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="16" height="16">
          <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
        </svg>
      )
    case 'comment':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="16" height="16">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
      )
    default:
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="16" height="16">
          <circle cx="12" cy="12" r="10" />
          <line x1="12" y1="16" x2="12" y2="12" />
          <line x1="12" y1="8" x2="12.01" y2="8" />
        </svg>
      )
  }
}

export function NotificationPage() {
  const { notifications, markAsRead } = useNotifications()
  const [activeTab, setActiveTab] = useState<NotificationTab>('all')
  const navigate = useNavigate()

  const filtered =
    activeTab === 'all'
      ? notifications
      : notifications.filter((n) => n.type === activeTab)

  const handleCardClick = useCallback(
    (id: string, isRead: boolean, sourcePostId?: string) => {
      if (!isRead) markAsRead(id)
      if (sourcePostId) {
        navigate(`/posts?highlightId=${encodeURIComponent(sourcePostId)}`)
      }
    },
    [markAsRead, navigate],
  )

  return (
    <section className="page notif-page" aria-label="消息中心">
      <header className="page-header notif-page-header">
        <div>
          <h1 className="page-title">消息中心</h1>
          <p className="page-subtitle">你的互动通知</p>
        </div>
      </header>

      <div className="notif-grid" aria-label="消息列表">
        <section className="notif-list-panel" aria-label="通知列表">
          <div className="notif-tabs" role="tablist" aria-label="通知类型筛选">
            {TAB_OPTIONS.map((tab) => (
              <button
                key={tab.key}
                aria-selected={activeTab === tab.key}
                className={`notif-tab${activeTab === tab.key ? ' notif-tab--active' : ''}`}
                onClick={() => setActiveTab(tab.key)}
                role="tab"
                type="button"
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="notif-list">
            {filtered.length === 0 ? (
              <div className="notif-empty">暂无此类消息</div>
            ) : (
              filtered.map((n) => (
                <article
                  key={n.id}
                  className={`notif-card${n.isRead ? '' : ' notif-card--unread'}`}
                  onClick={() => handleCardClick(n.id, n.isRead, n.source_post_id)}
                >
                  <span className={`notif-type-icon ${n.type}`}>
                    <NotifTypeIcon type={n.type} />
                  </span>
                  <div className="notif-card-body">
                    <div className="notif-card-title">{n.title}</div>
                    <div className="notif-card-content">{n.content}</div>
                    <div className="notif-card-meta">
                      <span className="notif-card-time">{formatRelativeTime(n.created_at)}</span>
                      {n.source_post_id ? (
                        <button className="notif-card-source" type="button" tabIndex={-1}>
                          查看原帖
                        </button>
                      ) : (
                        <span />
                      )}
                    </div>
                  </div>
                </article>
              ))
            )}
          </div>
        </section>

        <aside className="notif-side-stack" aria-label="推荐关注">
          <section className="hot-panel" aria-labelledby="follow-recommendation-title">
            <div className="hot-panel-heading">
              <h2 className="hot-panel-title" id="follow-recommendation-title">
                推荐关注
              </h2>
              <span className="hot-panel-badge">即将上线</span>
            </div>
            <p className="hot-status">推荐关注功能暂未开放。</p>
          </section>
        </aside>
      </div>
    </section>
  )
}
