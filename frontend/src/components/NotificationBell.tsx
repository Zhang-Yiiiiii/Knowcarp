// 顶部消息铃铛：图标按钮 + 未读徽章 + 下拉消息面板。
// 仅在已登录时渲染，click-outside-to-close 参考 UserMenu 模式。

import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { BellIcon } from './icons'
import { useNotifications } from '../features/notifications/useNotifications'

/** 下拉面板最多展示的消息条数。 */
const DROPDOWN_MAX = 8

/** 格式化相对时间（与 HTML 预览中的逻辑一致）。 */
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

/** 通知类型对应的小图标 SVG path。 */
function NotifTypeIcon({ type }: { type: string }) {
  switch (type) {
    case 'like':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="14" height="14">
          <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3H14z" />
          <path d="M7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3" />
        </svg>
      )
    case 'collect':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="14" height="14">
          <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
        </svg>
      )
    case 'comment':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="14" height="14">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
      )
    default:
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" width="14" height="14">
          <circle cx="12" cy="12" r="10" />
          <line x1="12" y1="16" x2="12" y2="12" />
          <line x1="12" y1="8" x2="12.01" y2="8" />
        </svg>
      )
  }
}

export function NotificationBell() {
  const { notifications, unreadCount, markAsRead, markAllRead } = useNotifications()
  const [isOpen, setIsOpen] = useState(false)
  const bellRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  // 点击外部关闭下拉面板
  useEffect(() => {
    if (!isOpen) return
    const handler = (e: MouseEvent) => {
      if (bellRef.current && !bellRef.current.contains(e.target as Node)) {
        setIsOpen(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [isOpen])

  const handleItemClick = useCallback(
    (id: string, sourcePostId?: string) => {
      markAsRead(id)
      setIsOpen(false)
      if (sourcePostId) {
        navigate(`/posts?highlightId=${encodeURIComponent(sourcePostId)}`)
      }
    },
    [markAsRead, navigate],
  )

  const handleMarkAllRead = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation()
      markAllRead()
    },
    [markAllRead],
  )

  // 下拉面板取最近未读+已读共 DROPDOWN_MAX 条
  const unread = notifications.filter((n) => !n.isRead)
  const read = notifications.filter((n) => n.isRead)
  const displayItems = [...unread, ...read].slice(0, DROPDOWN_MAX)

  return (
    <div className="notif-bell" ref={bellRef}>
      <button
        className="notif-bell-btn"
        type="button"
        aria-label="消息通知"
        onClick={() => setIsOpen((prev) => !prev)}
      >
        <BellIcon />
        {unreadCount > 0 && (
          <span className={`notif-bell-badge${unreadCount > 99 ? ' notif-bell-badge--overflow' : ''}`}>
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <div className="notif-bell-dropdown">
          <div className="notif-bell-dropdown-header">
            <span className="notif-bell-dropdown-title">消息</span>
            <button className="notif-bell-mark-read" type="button" onClick={handleMarkAllRead}>
              全部已读
            </button>
          </div>

          <div className="notif-bell-dropdown-list">
            {displayItems.length === 0 ? (
              <div className="notif-bell-empty">暂无消息</div>
            ) : (
              displayItems.map((n) => (
                <div
                  key={n.id}
                  className={`notif-bell-item${n.isRead ? '' : ' notif-bell-item--unread'}`}
                  onClick={() => handleItemClick(n.id, n.source_post_id)}
                >
                  <span className={`notif-type-icon ${n.type}`}>
                    <NotifTypeIcon type={n.type} />
                  </span>
                  <div className="notif-bell-item-body">
                    <div className="notif-bell-item-title">{n.title}</div>
                    <div className="notif-bell-item-content">{n.content}</div>
                    <div className="notif-bell-item-time">{formatRelativeTime(n.created_at)}</div>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="notif-bell-dropdown-footer">
            <button
              className="notif-bell-dropdown-link"
              type="button"
              onClick={() => {
                setIsOpen(false)
                navigate('/settings/notification')
              }}
            >
              设置
            </button>
            <button
              className="notif-bell-dropdown-link"
              type="button"
              onClick={() => {
                setIsOpen(false)
                navigate('/notification')
              }}
            >
              查看全部消息
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
