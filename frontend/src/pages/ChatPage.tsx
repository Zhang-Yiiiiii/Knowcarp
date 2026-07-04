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
import { useTextToSpeech } from '../features/chat/voice/useTextToSpeech'
import { stripMarkdownForSpeech } from '../features/chat/voice/useTextToSpeech'
import { SpeakerIcon, SpeakerOffIcon } from '../components/icons'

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

const mobileMediaQuery = '(max-width: 680px)'

function getIsMobileViewport() {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia(mobileMediaQuery).matches
    : false
}

function useIsMobileViewport() {
  const [isMobile, setIsMobile] = useState(getIsMobileViewport)

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return
    }

    const mediaQuery = window.matchMedia(mobileMediaQuery)
    const handleChange = (event: MediaQueryListEvent) => {
      setIsMobile(event.matches)
    }

    mediaQuery.addEventListener('change', handleChange)
    return () => mediaQuery.removeEventListener('change', handleChange)
  }, [])

  return isMobile
}

export function ChatPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [isSidebarOpen, setIsSidebarOpen] = useState(true)
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false)
  const draft = searchParams.get('draft') ?? ''
  const { settings, updateSettings } = useSettings()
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
  const tts = useTextToSpeech(settings.voiceTtsProvider, settings.apiBaseUrl)
  // 已自动朗读过的消息 id，避免重复朗读同一条。
  const autoSpokenIdRef = useRef<string | null>(null)
  const speakMessage = (id: string, content: string) => {
    tts.speak(id, stripMarkdownForSpeech(content))
  }
  const toggleAutoSpeak = () => {
    if (settings.voiceAutoSpeak) {
      tts.stop()
    }
    updateSettings({ voiceAutoSpeak: !settings.voiceAutoSpeak })
  }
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

  // 喇叭开关开启时，最新一条 assistant 回答完成后自动朗读（每条只读一次）。
  useEffect(() => {
    if (!settings.voiceAutoSpeak || isSending) {
      return
    }
    const last = messages[messages.length - 1]
    if (
      last &&
      last.role === 'assistant' &&
      last.status === 'sent' &&
      last.content &&
      autoSpokenIdRef.current !== last.id
    ) {
      autoSpokenIdRef.current = last.id
      tts.speak(last.id, stripMarkdownForSpeech(last.content))
    }
    // tts 引用稳定，故意不入依赖避免重复触发。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.voiceAutoSpeak, isSending, lastMessageKey])

  const handleLeaderboardClick = (sampleQuestion: string) => {
    setPrefill((prev) => ({
      value: sampleQuestion,
      nonce: (prev?.nonce ?? 0) + 1,
    }))
  }

  const isMobile = useIsMobileViewport()

  const openSidebar = () => {
    if (isMobile) {
      setMobileSidebarOpen(true)
    } else {
      setIsSidebarOpen(true)
    }
  }

  const closeSidebar = () => {
    setMobileSidebarOpen(false)
    setIsSidebarOpen(false)
  }

  return (
    <div
      className={
        isSidebarOpen ? 'chat-shell' : 'chat-shell chat-shell--sidebar-hidden'
      }
    >
      {/* 移动端：侧边栏遮罩 + 抽屉 overlay */}
      {isMobile && (
        <>
          {mobileSidebarOpen && (
            <>
              <div
                className="chat-sidebar-backdrop"
                onClick={closeSidebar}
                aria-hidden="true"
              />
              <ChatSessionSidebar
                conversations={conversations}
                activeConversationId={activeConversationId}
                searchText={conversationSearchText}
                isLoading={isLoadingConversations}
                error={conversationListError}
                deletingConversationId={deletingConversationId}
                disabled={isSending || isLoadingConversation}
                onCloseSidebar={closeSidebar}
                onSearchTextChange={setConversationSearchText}
                onStartNewConversation={startNewConversation}
                onOpenConversation={openConversation}
                onDeleteConversation={(conversationId) => {
                  void deleteConversationById(conversationId)
                }}
              />
            </>
          )}
          {!mobileSidebarOpen && (
            <button
              className="chat-sidebar-dock"
              type="button"
              aria-label="打开边栏"
              onClick={openSidebar}
            >
              <SidebarPanelIcon direction="open" />
              <span className="chat-sidebar-dock-tooltip" aria-hidden="true">
                打开边栏
              </span>
            </button>
          )}
        </>
      )}

      {/* 桌面端：侧边栏（在网格内）或 dock 按钮 */}
      {!isMobile && (
        isSidebarOpen ? (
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
            onClick={openSidebar}
          >
            <SidebarPanelIcon direction="open" />
            <span className="chat-sidebar-dock-tooltip" aria-hidden="true">
              打开边栏
            </span>
          </button>
        )
      )}

      <section className="page chat-main" aria-label="聊天">
        <header className="page-header">
          <div>
            <h1 className="page-title">聊天</h1>
            <p className="page-subtitle">校园生活智能问答</p>
          </div>
          {tts.supported && (
            <button
              type="button"
              className={`chat-tts-toggle${settings.voiceAutoSpeak ? ' chat-tts-toggle--on' : ''}`}
              aria-label={settings.voiceAutoSpeak ? '关闭自动朗读' : '开启自动朗读'}
              aria-pressed={settings.voiceAutoSpeak}
              title={
                settings.voiceAutoSpeak
                  ? '自动朗读已开启，点击关闭'
                  : '自动朗读已关闭，点击开启'
              }
              onClick={toggleAutoSpeak}
            >
              {settings.voiceAutoSpeak ? (
                <SpeakerIcon width={18} height={18} />
              ) : (
                <SpeakerOffIcon width={18} height={18} />
              )}
            </button>
          )}
        </header>

        <div className="chat-body" ref={bodyRef}>
          {isLoadingConversation && messages.length === 0 ? (
            <p className="chat-loading">正在加载会话…</p>
          ) : (
            <MessageList
              messages={messages}
              isSending={isSending}
              onSuggestionClick={send}
              ttsSupported={tts.supported}
              speakingId={tts.speakingId}
              onSpeak={speakMessage}
              onStopSpeak={tts.stop}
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
          sttProvider={settings.voiceSttProvider}
          apiBaseUrl={settings.apiBaseUrl}
        />
      </section>

      <LeaderboardPanel
        apiBaseUrl={settings.apiBaseUrl}
        onItemClick={handleLeaderboardClick}
      />
    </div>
  )
}
