// 聊天消息列表：展示历史消息、空状态与"思考中"占位。

import type { ChatMessage } from './types'

interface MessageListProps {
  messages: ChatMessage[]
  isSending: boolean
}

export function MessageList({ messages, isSending }: MessageListProps) {
  if (messages.length === 0 && !isSending) {
    return (
      <div className="chat-empty" role="status">
        <p className="chat-empty-title">👋 你好，我是博学小鲤</p>
        <p className="chat-empty-hint">
          问我校历、食堂、图书馆、宿舍报修、社团联系方式等校园生活问题吧。
        </p>
      </div>
    )
  }

  return (
    <ul className="chat-messages">
      {messages.map((message) => (
        <li
          key={message.id}
          className={`chat-message chat-message--${message.role}`}
        >
          <span className="chat-message-role">
            {message.role === 'user' ? '我' : '小鲤'}
          </span>
          <div className="chat-message-bubble" data-status={message.status}>
            {message.content}
            {message.status === 'error' && (
              <span className="chat-message-flag"> · 发送失败</span>
            )}
          </div>
        </li>
      ))}
      {isSending && (
        <li className="chat-message chat-message--assistant">
          <span className="chat-message-role">小鲤</span>
          <div
            className="chat-message-bubble chat-message-bubble--typing"
            role="status"
          >
            正在思考…
          </div>
        </li>
      )}
    </ul>
  )
}
