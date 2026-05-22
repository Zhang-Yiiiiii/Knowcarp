// 聊天板块：对接 Knowcarp 后端的校园生活智能问答。

import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ChatInput } from '../features/chat/ChatInput'
import { MessageList } from '../features/chat/MessageList'
import { useChat } from '../features/chat/useChat'
import { useSettings } from '../features/settings/useSettings'

export function ChatPage() {
  const [searchParams] = useSearchParams()
  const draft = searchParams.get('draft') ?? ''
  const { settings } = useSettings()
  const { messages, isSending, error, send, reset } = useChat({
    apiBaseUrl: settings.apiBaseUrl,
    userId: settings.userId,
  })
  const bodyRef = useRef<HTMLDivElement>(null)

  // 新消息到达时把对话区滚动到底部。
  useEffect(() => {
    const body = bodyRef.current
    if (body) {
      body.scrollTop = body.scrollHeight
    }
  }, [messages.length, isSending])

  return (
    <section className="page chat-page" aria-label="聊天">
      <header className="page-header">
        <div>
          <h1 className="page-title">聊天</h1>
          <p className="page-subtitle">校园生活智能问答</p>
        </div>
        <button
          className="ghost-button"
          type="button"
          onClick={reset}
          disabled={messages.length === 0 && !error}
        >
          新对话
        </button>
      </header>

      <div className="chat-body" ref={bodyRef}>
        <MessageList
          messages={messages}
          isSending={isSending}
          onSuggestionClick={send}
        />
      </div>

      {error && (
        <p className="chat-error" role="alert">
          {error}
        </p>
      )}

      <ChatInput
        key={draft}
        disabled={isSending}
        onSend={send}
        initialDraft={draft}
      />
    </section>
  )
}
