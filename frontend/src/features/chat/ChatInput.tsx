// 聊天输入框：支持 Enter 发送、Shift+Enter 换行。

import { useState } from 'react'
import { SendIcon } from '../../components/icons'

interface ChatInputProps {
  disabled: boolean
  onSend: (content: string) => void
  initialDraft?: string
}

export function ChatInput({ disabled, onSend, initialDraft = '' }: ChatInputProps) {
  const [value, setValue] = useState(initialDraft)

  const submit = () => {
    const content = value.trim()
    if (!content || disabled) {
      return
    }
    onSend(content)
    setValue('')
  }

  return (
    <form
      className="chat-input"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <textarea
        className="chat-input-field"
        aria-label="消息输入框"
        placeholder="输入校园生活问题，Enter 发送，Shift+Enter 换行"
        rows={2}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault()
            submit()
          }
        }}
      />
      <button
        className="chat-input-send"
        type="submit"
        disabled={disabled || !value.trim()}
      >
        <SendIcon width={18} height={18} />
        <span>发送</span>
      </button>
    </form>
  )
}
