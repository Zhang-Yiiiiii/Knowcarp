// 聊天输入框：支持 Enter 发送、Shift+Enter 换行。
// 内部维护输入文本；父组件可通过 `prefill` 注入文本（如排行榜回填）。

import { useEffect, useRef, useState } from 'react'
import { SendIcon } from '../../components/icons'

interface ChatInputProps {
  disabled: boolean
  onSend: (content: string, files: File[]) => void
  /** 外部塞入的预填文本；变化时覆盖当前输入框并聚焦。null 表示不预填。 */
  prefill?: { value: string; nonce: number } | null
}

export function ChatInput({ disabled, onSend, prefill }: ChatInputProps) {
  const [value, setValue] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const lastNonceRef = useRef<number | null>(null)

  // prefill.nonce 变化时把外部文本灌进输入框并聚焦光标到末尾。
  // 用 nonce（递增计数）而不是 value 本身做触发条件，
  // 避免"同一个问题点两次第二次不生效"的问题。
  useEffect(() => {
    if (!prefill) {
      return
    }
    if (lastNonceRef.current === prefill.nonce) {
      return
    }
    lastNonceRef.current = prefill.nonce
    setValue(prefill.value)
    const node = textareaRef.current
    if (node) {
      node.focus()
      node.setSelectionRange(prefill.value.length, prefill.value.length)
    }
  }, [prefill])

  const submit = () => {
    const content = value.trim()
    if ((!content && files.length === 0) || disabled) {
      return
    }
    onSend(content, files)
    setValue('')
    setFiles([])
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  return (
    <form
      className="chat-input"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <div className="chat-input-toolbar">
        <input
          ref={fileInputRef}
          type="file"
          multiple
          hidden
          accept=".txt,.md,.markdown,.pdf,image/*"
          onChange={(event) => {
            const selectedFiles = Array.from(event.target.files ?? [])
            if (selectedFiles.length === 0) {
              return
            }
            setFiles((prev) => [...prev, ...selectedFiles])
            event.target.value = ''
          }}
        />
        <button
          className="chat-input-attach"
          type="button"
          disabled={disabled}
          onClick={() => fileInputRef.current?.click()}
        >
          添加附件
        </button>
        {files.length > 0 && (
          <ul className="chat-input-attachments" aria-label="已选择附件">
            {files.map((file, index) => (
              <li key={`${file.name}-${file.size}-${index}`}>
                <span>{file.name}</span>
                <button
                  type="button"
                  className="chat-input-attachment-remove"
                  onClick={() => {
                    setFiles((prev) => prev.filter((_, itemIndex) => itemIndex !== index))
                  }}
                >
                  移除
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <textarea
        ref={textareaRef}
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
        disabled={disabled || (!value.trim() && files.length === 0)}
      >
        <SendIcon width={18} height={18} />
        <span>发送</span>
      </button>
    </form>
  )
}
