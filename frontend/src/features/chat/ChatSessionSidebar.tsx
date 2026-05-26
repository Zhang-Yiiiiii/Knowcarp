import { useEffect, useRef, useState } from 'react'
import { SidebarPanelIcon } from './SidebarPanelIcon'
import type { ChatConversationSummary } from './types'

interface ChatSessionSidebarProps {
  conversations: ChatConversationSummary[]
  activeConversationId: string | null
  searchText: string
  isLoading: boolean
  error: string | null
  deletingConversationId: string | null
  disabled?: boolean
  onCloseSidebar: () => void
  onSearchTextChange: (value: string) => void
  onStartNewConversation: () => void
  onOpenConversation: (conversationId: string) => void
  onDeleteConversation: (conversationId: string) => void
}

export function ChatSessionSidebar({
  conversations,
  activeConversationId,
  searchText,
  isLoading,
  error,
  deletingConversationId,
  disabled = false,
  onCloseSidebar,
  onSearchTextChange,
  onStartNewConversation,
  onOpenConversation,
  onDeleteConversation,
}: ChatSessionSidebarProps) {
  const [menuConversationId, setMenuConversationId] = useState<string | null>(
    null,
  )
  const actionMenuRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (menuConversationId === null) {
      return
    }

    function handlePointerDown(event: PointerEvent) {
      if (actionMenuRef.current?.contains(event.target as Node)) {
        return
      }
      setMenuConversationId(null)
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setMenuConversationId(null)
      }
    }

    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [menuConversationId])

  return (
    <aside className="chat-sidebar" aria-label="历史会话">
      <div className="chat-sidebar-header">
        <button
          className="chat-sidebar-new"
          type="button"
          onClick={onStartNewConversation}
          disabled={disabled}
        >
          新对话
        </button>
        <button
          className="chat-sidebar-icon-button"
          type="button"
          aria-label="收起边栏"
          onClick={onCloseSidebar}
        >
          <SidebarPanelIcon direction="close" />
        </button>
      </div>

      <label className="chat-sidebar-search" htmlFor="chat-session-search">
        <span className="chat-sidebar-search-label">搜索会话</span>
        <input
          id="chat-session-search"
          type="search"
          value={searchText}
          placeholder="按标题、消息或语义搜索"
          onChange={(event) => onSearchTextChange(event.target.value)}
          disabled={disabled}
        />
      </label>

      <div className="chat-sidebar-section-header">
        <p className="chat-sidebar-section-title">最近</p>
        <p
          className={
            error
              ? 'chat-sidebar-status chat-sidebar-status--error'
              : 'chat-sidebar-status'
          }
          role={error ? 'alert' : undefined}
          aria-live="polite"
        >
          {error ?? '\u00a0'}
        </p>
      </div>

      <div className="chat-sidebar-body">
        {isLoading && conversations.length === 0 && (
          <p className="chat-sidebar-empty">加载中…</p>
        )}

        {!isLoading && conversations.length === 0 && !error && (
          <p className="chat-sidebar-empty">还没有历史会话，发起第一条提问吧。</p>
        )}

        {conversations.length > 0 && (
          <ol className="chat-sidebar-list">
            {conversations.map((conversation) => {
              const isActive = conversation.id === activeConversationId
              const isDeleting = deletingConversationId === conversation.id
              const isMenuOpen = menuConversationId === conversation.id

              return (
                <li
                  className={
                    isMenuOpen
                      ? 'chat-sidebar-row chat-sidebar-row--menu-open'
                      : 'chat-sidebar-row'
                  }
                  key={conversation.id}
                >
                  <button
                    type="button"
                    className={
                      isActive
                        ? 'chat-sidebar-item chat-sidebar-item--active'
                        : 'chat-sidebar-item'
                    }
                    aria-current={isActive ? 'page' : undefined}
                    onClick={() => {
                      setMenuConversationId(null)
                      onOpenConversation(conversation.id)
                    }}
                    disabled={disabled}
                  >
                    <span
                      className="chat-sidebar-item-title"
                      title={conversation.title}
                    >
                      {conversation.title}
                    </span>
                    <span className="chat-sidebar-item-meta">
                      <span>{formatConversationDate(conversation.lastMessageAt)}</span>
                      <span>{conversation.messageCount} 条消息</span>
                    </span>
                  </button>

                  <div
                    className="chat-sidebar-row-actions"
                    ref={isMenuOpen ? actionMenuRef : undefined}
                  >
                    <button
                      type="button"
                      className="chat-sidebar-menu-trigger"
                      aria-label={`会话操作 ${conversation.title}`}
                      aria-haspopup="menu"
                      aria-expanded={isMenuOpen}
                      onClick={(event) => {
                        event.stopPropagation()
                        setMenuConversationId((currentId) =>
                          currentId === conversation.id ? null : conversation.id,
                        )
                      }}
                      disabled={disabled || isDeleting}
                    >
                      <OverflowMenuIcon />
                    </button>

                    {isMenuOpen ? (
                      <div
                        className="chat-sidebar-menu"
                        role="menu"
                        aria-label={`${conversation.title} 操作菜单`}
                      >
                        <button
                          type="button"
                          className="chat-sidebar-menu-item chat-sidebar-menu-item--danger"
                          role="menuitem"
                          onClick={(event) => {
                            event.stopPropagation()
                            setMenuConversationId(null)
                            onDeleteConversation(conversation.id)
                          }}
                          disabled={disabled || isDeleting}
                        >
                          {isDeleting ? '删除中…' : '删除'}
                        </button>
                      </div>
                    ) : null}
                  </div>
                </li>
              )
            })}
          </ol>
        )}
      </div>
    </aside>
  )
}

function OverflowMenuIcon() {
  return (
    <svg
      aria-hidden="true"
      className="chat-sidebar-menu-icon"
      viewBox="0 0 20 20"
      fill="currentColor"
    >
      <circle cx="4" cy="10" r="1.5" />
      <circle cx="10" cy="10" r="1.5" />
      <circle cx="16" cy="10" r="1.5" />
    </svg>
  )
}

function formatConversationDate(iso: string): string {
  const value = new Date(iso)
  if (Number.isNaN(value.getTime())) {
    return '最近'
  }

  const now = Date.now()
  const diffMinutes = Math.floor((now - value.getTime()) / 60000)
  if (diffMinutes < 1) {
    return '刚刚'
  }
  if (diffMinutes < 60) {
    return `${diffMinutes} 分钟前`
  }

  const diffHours = Math.floor(diffMinutes / 60)
  if (diffHours < 24) {
    return `${diffHours} 小时前`
  }

  return `${value.getMonth() + 1}/${value.getDate()}`
}