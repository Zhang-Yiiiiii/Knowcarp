// 聊天板块：对接 Knowcarp 后端的校园生活智能问答。
// 布局：主聊天（左）+ 排行榜面板（右），窄屏堆叠为单列。

import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ChatSessionSidebar } from '../features/chat/ChatSessionSidebar'
import { SidebarPanelIcon } from '../features/chat/SidebarPanelIcon'
import { ChatInput } from '../features/chat/ChatInput'
import { MessageList } from '../features/chat/MessageList'
import { useChatWorkspace } from '../features/chat/useChatWorkspace'
import type { ChatMessage, ContributionSuggestion } from '../features/chat/types'
import { ContributionCard } from '../features/contribution/ContributionCard'
import { LeaderboardPanel } from '../features/leaderboard/LeaderboardPanel'
import { useSettings } from '../features/settings/useSettings'

interface ContributionContext {
  assistantId: string
  suggestion: ContributionSuggestion
}

// 仅针对最新一条 assistant 消息：若它判定为「没找到」且带有求助草稿，返回卡片所需上下文。
function findContributionContext(messages: ChatMessage[]): ContributionContext | null {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const message = messages[i]
    if (message.role !== 'assistant') {
      continue
    }
    const suggestion = message.grounding?.contributionSuggestion
    if (message.grounding?.answerFound === false && suggestion) {
      return { assistantId: message.id, suggestion }
    }
    return null
  }
  return null
}

export function ChatPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [isSidebarOpen, setIsSidebarOpen] = useState(true)
  const draft = searchParams.get('draft') ?? ''
  const { settings } = useSettings()
  const {
    messages,
    isSending,
    chatError,
    send,
    startNewConversation,
    activeConversationId,
    isLoadingConversation,
    conversationLoadError,
    conversations,
    conversationSearchText,
    setConversationSearchText,
    isLoadingConversations,
    conversationListError,
    deletingConversationId,
    openConversation,
    deleteConversationById,
  } = useChatWorkspace({
    apiBaseUrl: settings.apiBaseUrl,
    enableStreaming: settings.chatStreamEnabled,
    userId: settings.userId,
    searchParams,
    setSearchParams,
  })
  const bodyRef = useRef<HTMLDivElement>(null)
  const error = chatError ?? conversationLoadError
  const lastMessage = messages[messages.length - 1]
  const lastMessageKey = lastMessage
    ? `${messages.length}:${lastMessage.id}:${lastMessage.content.length}:${lastMessage.status}:${lastMessage.activity?.phase ?? ''}:${lastMessage.activity?.label ?? ''}`
    : '0'
  // 排行榜点击 / URL ?draft= 时灌给 ChatInput 的预填文本；nonce 让同一文本多次触发也能重灌。
  const [prefill, setPrefill] = useState<{ value: string; nonce: number } | null>(
    null,
  )
  // 记录用户对哪条 assistant 消息的贡献卡片点了「先不用了」，避免重复弹出。
  const [dismissedAssistantId, setDismissedAssistantId] = useState<string | null>(null)
  const contribution = findContributionContext(messages)

  // URL 带 ?draft= 时把问题预填进输入框（不自动发送），nonce 确保同内容也能触发重填。
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (draft) {
      setPrefill((prev) => ({ value: draft, nonce: (prev?.nonce ?? 0) + 1 }))
    }
  }, [draft])
  /* eslint-enable react-hooks/set-state-in-effect */

  // 新消息到达时把对话区滚动到底部。
  useEffect(() => {
    const body = bodyRef.current
    if (body) {
      body.scrollTop = body.scrollHeight
    }
  }, [isSending, lastMessageKey])

  const handleLeaderboardClick = (sampleQuestion: string) => {
    setPrefill((prev) => ({
      value: sampleQuestion,
      nonce: (prev?.nonce ?? 0) + 1,
    }))
  }

  return (
    <div
      className={
        isSidebarOpen ? 'chat-shell' : 'chat-shell chat-shell--sidebar-hidden'
      }
    >
      {isSidebarOpen ? (
        <ChatSessionSidebar
          conversations={conversations}
          activeConversationId={activeConversationId}
          searchText={conversationSearchText}
          isLoading={isLoadingConversations}
          error={conversationListError}
          deletingConversationId={deletingConversationId}
          disabled={isSending || isLoadingConversation}
          onCloseSidebar={() => setIsSidebarOpen(false)}
          onSearchTextChange={setConversationSearchText}
          onStartNewConversation={startNewConversation}
          onOpenConversation={openConversation}
          onDeleteConversation={(conversationId) => {
            void deleteConversationById(conversationId)
          }}
        />
      ) : (
        <button
          className="chat-sidebar-dock"
          type="button"
          aria-label="打开边栏"
          onClick={() => setIsSidebarOpen(true)}
        >
          <SidebarPanelIcon direction="open" />
          <span className="chat-sidebar-dock-tooltip" aria-hidden="true">
            打开边栏
          </span>
        </button>
      )}

      <section className="page chat-main" aria-label="聊天">
        <header className="page-header">
          <div>
            <h1 className="page-title">聊天</h1>
            <p className="page-subtitle">校园生活智能问答</p>
          </div>
        </header>

        <div className="chat-body" ref={bodyRef}>
          {isLoadingConversation && messages.length === 0 ? (
            <p className="chat-loading">正在加载会话…</p>
          ) : (
            <MessageList
              messages={messages}
              isSending={isSending}
              onSuggestionClick={send}
            />
          )}
          {contribution &&
          !isSending &&
          contribution.assistantId !== dismissedAssistantId ? (
            <ContributionCard
              apiBaseUrl={settings.apiBaseUrl}
              userId={settings.userId}
              suggestion={contribution.suggestion}
              onDismiss={() => setDismissedAssistantId(contribution.assistantId)}
            />
          ) : null}
        </div>

        {error && (
          <p className="chat-error" role="alert">
            {error}
          </p>
        )}

        <ChatInput
          disabled={isSending || isLoadingConversation}
          onSend={send}
          prefill={prefill}
        />
      </section>

      <LeaderboardPanel
        apiBaseUrl={settings.apiBaseUrl}
        onItemClick={handleLeaderboardClick}
      />
    </div>
  )
}
