// 聊天板块：对接 Knowcarp 后端的校园生活智能问答。

import { ChatInput } from '../features/chat/ChatInput'
import { MessageList } from '../features/chat/MessageList'
import { useChat } from '../features/chat/useChat'
import { useSettings } from '../features/settings/useSettings'

export function ChatPage() {
  const { settings } = useSettings()
  const { messages, isSending, error, send, reset } = useChat({
    apiBaseUrl: settings.apiBaseUrl,
    userId: settings.userId,
  })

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

      <div className="chat-body">
        <MessageList messages={messages} isSending={isSending} />
      </div>

      {error && (
        <p className="chat-error" role="alert">
          {error}
        </p>
      )}

      <ChatInput disabled={isSending} onSend={send} />
    </section>
  )
}
