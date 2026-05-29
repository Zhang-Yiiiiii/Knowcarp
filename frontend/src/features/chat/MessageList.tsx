// 聊天消息列表：头像气泡、模式徽章、来源引用、空状态、思考动画。

import type { ChatMessage } from './types'
import { MarkdownContent } from './MarkdownContent'
import { KoiMark, SourceIcon, SparkleIcon } from '../../components/icons'

const SUGGESTIONS = [
  '图书馆借阅区几点关门？',
  '宿舍报修怎么申请？',
  '食堂营业到几点？',
  '校园卡丢了怎么办？',
]

interface MessageListProps {
  messages: ChatMessage[]
  isSending: boolean
  onSuggestionClick?: (question: string) => void
}

function ActivityBadge({ activity }: { activity: ChatMessage['activity'] }) {
  if (!activity) {
    return null
  }

  return (
    <span className="chat-activity" data-phase={activity.phase} role="status">
      <span className="chat-activity-pulse" aria-hidden="true" />
      {activity.label}
    </span>
  )
}

function ModeBadge({ mode }: { mode?: string }) {
  if (!mode) {
    return null
  }
  const isLlm = mode === 'rag+llm'
  return (
    <span className={`mode-badge mode-badge--${isLlm ? 'llm' : 'retrieval'}`}>
      <SparkleIcon width={12} height={12} />
      {isLlm ? '智能回答' : '检索结果'}
    </span>
  )
}

function SourceList({ sources }: { sources: NonNullable<ChatMessage['sources']> }) {
  if (sources.length === 0) {
    return null
  }
  return (
    <details className="sources">
      <summary className="sources-summary">
        <SourceIcon width={13} height={13} />
        参考来源 · {sources.length}
      </summary>
      <ol className="sources-list">
        {sources.map((source, index) => (
          <li key={`${source.fileName}-${index}`} className="source-item">
            <span className="source-file">{source.fileName}</span>
            <span className="source-snippet">{source.snippet}</span>
          </li>
        ))}
      </ol>
    </details>
  )
}

function AttachmentList({
  attachments,
}: {
  attachments: NonNullable<ChatMessage['attachments']>
}) {
  if (attachments.length === 0) {
    return null
  }
  return (
    <ul className="chat-attachments">
      {attachments.map((attachment) => (
        <li key={attachment.id} className="chat-attachment-item">
          <span className="chat-attachment-name">{attachment.fileName}</span>
          <span className="chat-attachment-meta">{attachment.kind}</span>
        </li>
      ))}
    </ul>
  )
}

export function MessageList({
  messages,
  isSending,
  onSuggestionClick,
}: MessageListProps) {
  const hasPendingAssistant = messages.some(
    (message) => message.role === 'assistant' && message.status === 'pending',
  )

  if (messages.length === 0 && !isSending) {
    return (
      <div className="chat-empty">
        <span className="chat-empty-badge" aria-hidden="true">
          <KoiMark width={36} height={36} />
        </span>
        <p className="chat-empty-title">你好，我是博学小鲤</p>
        <p className="chat-empty-hint">
          华南理工大学校园生活百事通。问我校历、食堂、图书馆、宿舍报修、社团联系方式等问题。
        </p>
        {onSuggestionClick && (
          <div className="chat-suggestions">
            {SUGGESTIONS.map((question) => (
              <button
                key={question}
                type="button"
                className="chat-suggestion"
                onClick={() => onSuggestionClick(question)}
              >
                {question}
              </button>
            ))}
          </div>
        )}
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
          <span
            className={`chat-avatar chat-avatar--${message.role}`}
            aria-hidden="true"
          >
            {message.role === 'assistant' ? (
              <KoiMark width={18} height={18} />
            ) : (
              '我'
            )}
          </span>
          <div className="chat-stack">
            {message.role === 'assistant' && <ModeBadge mode={message.mode} />}
            {message.role === 'assistant' && message.status === 'pending' && (
              <ActivityBadge activity={message.activity} />
            )}
            <div className="chat-bubble" data-status={message.status}>
              {message.status === 'pending' && !message.content ? (
                <span className="chat-bubble--typing" aria-label="正在处理中">
                  <span className="typing-dot" />
                  <span className="typing-dot" />
                  <span className="typing-dot" />
                </span>
              ) : message.role === 'assistant' ? (
                <MarkdownContent content={message.content} />
              ) : (
                message.content
              )}
              {message.status === 'error' && (
                <span className="chat-bubble-flag"> · 发送失败</span>
              )}
            </div>
            {message.attachments && message.attachments.length > 0 && (
              <AttachmentList attachments={message.attachments} />
            )}
            {message.role === 'assistant' && message.sources && (
              <SourceList sources={message.sources} />
            )}
          </div>
        </li>
      ))}
      {isSending && !hasPendingAssistant && (
        <li className="chat-message chat-message--assistant">
          <span className="chat-avatar chat-avatar--assistant" aria-hidden="true">
            <KoiMark width={18} height={18} />
          </span>
          <div
            className="chat-bubble chat-bubble--typing"
            role="status"
            aria-label="正在思考"
          >
            <span className="typing-dot" />
            <span className="typing-dot" />
            <span className="typing-dot" />
          </div>
        </li>
      )}
    </ul>
  )
}
