// 聊天输入框：支持 Enter 发送、Shift+Enter 换行、附件上传（点击/拖拽），以及语音输入（麦克风）。
// 内部维护输入文本与已选附件；父组件可通过 `prefill` 注入文本（如排行榜回填）。
// 语音方案（本地 / API）由 sttProvider 决定，见 voice/useSpeechToText。

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  ArrowUpIcon,
  ChevronDownIcon,
  ImageIcon,
  MicIcon,
  PlusIcon,
  StopIcon,
  WordFileIcon,
} from '../../components/icons'
import type { VoiceProvider } from '../settings/types'
import { useSpeechToText } from './voice/useSpeechToText'

interface ChatInputProps {
  disabled: boolean
  onSend: (content: string, files: File[]) => void
  /** 外部塞入的预填文本；变化时覆盖当前输入框并聚焦。null 表示不预填。 */
  prefill?: { value: string; nonce: number } | null
  /** 语音输入方案：local（浏览器原生）/ offline（本机模型）/ api（后端云端）。 */
  sttProvider: VoiceProvider
  /** 后端地址，offline/api 方案上传转写用。 */
  apiBaseUrl: string
}

const MODEL_LABEL = 'Flash'
const MIN_VISIBLE_LINES = 1
const MAX_VISIBLE_LINES = 3
const FALLBACK_LINE_HEIGHT = 27.2

export function ChatInput({
  disabled,
  onSend,
  prefill,
  sttProvider,
  apiBaseUrl,
}: ChatInputProps) {
  const [value, setValue] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [isDragOver, setIsDragOver] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const lastNonceRef = useRef<number | null>(null)
  const dragDepthRef = useRef(0)
  // 开始录音时输入框里已有的文本，识别结果拼在它后面。
  const baseTextRef = useRef('')

  const speech = useSpeechToText({
    provider: sttProvider,
    apiBaseUrl,
    onTranscript: (text) => {
      const base = baseTextRef.current
      const next = base ? `${base.replace(/\s+$/, '')} ${text}` : text
      setValue(next)
    },
  })

  // 输入变化时自适应高度：最少 1 行、最多 3 行，超出则内部滚动。
  useLayoutEffect(() => {
    const node = textareaRef.current
    if (!node) {
      return
    }

    const styles = window.getComputedStyle(node)
    const lineHeight = parseFloat(styles.lineHeight) || FALLBACK_LINE_HEIGHT
    const paddingTop = parseFloat(styles.paddingTop) || 0
    const paddingBottom = parseFloat(styles.paddingBottom) || 0
    const minHeight = lineHeight * MIN_VISIBLE_LINES + paddingTop + paddingBottom
    const maxHeight = lineHeight * MAX_VISIBLE_LINES + paddingTop + paddingBottom

    node.style.height = '0px'
    const nextHeight = Math.min(
      Math.max(node.scrollHeight, minHeight),
      maxHeight,
    )
    node.style.height = `${nextHeight}px`
    node.style.overflowY = node.scrollHeight > maxHeight ? 'auto' : 'hidden'
  }, [value])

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

  const appendFiles = (nextFiles: File[]) => {
    if (nextFiles.length === 0) {
      return
    }
    setFiles((prev) => [...prev, ...nextFiles])
  }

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
    dragDepthRef.current = 0
    setIsDragOver(false)
  }

  const toggleRecording = () => {
    if (speech.isRecording || speech.isTranscribing) {
      speech.stop()
      return
    }
    baseTextRef.current = value
    speech.start()
  }

  const recording = speech.isRecording
  const transcribing = speech.isTranscribing

  return (
    <form
      className={`chat-input${recording ? ' chat-input--recording' : ''}`}
      data-drop-active={isDragOver}
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
      onDragEnter={(event) => {
        if (!_hasDraggedFiles(event.dataTransfer)) {
          return
        }
        event.preventDefault()
        dragDepthRef.current += 1
        setIsDragOver(true)
      }}
      onDragOver={(event) => {
        if (!_hasDraggedFiles(event.dataTransfer)) {
          return
        }
        event.preventDefault()
        event.dataTransfer.dropEffect = 'copy'
        if (!isDragOver) {
          setIsDragOver(true)
        }
      }}
      onDragLeave={(event) => {
        if (!_hasDraggedFiles(event.dataTransfer)) {
          return
        }
        event.preventDefault()
        dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
        if (dragDepthRef.current === 0) {
          setIsDragOver(false)
        }
      }}
      onDrop={(event) => {
        if (!_hasDraggedFiles(event.dataTransfer)) {
          return
        }
        event.preventDefault()
        dragDepthRef.current = 0
        setIsDragOver(false)
        if (disabled) {
          return
        }
        appendFiles(Array.from(event.dataTransfer.files))
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        multiple
        hidden
        accept=".txt,.md,.markdown,.pdf,.docx,image/*"
        onChange={(event) => {
          const selectedFiles = Array.from(event.target.files ?? [])
          appendFiles(selectedFiles)
          event.target.value = ''
        }}
      />

      {files.length > 0 && (
        <ul className="chat-input-attachments" aria-label="已选择附件">
          {files.map((file, index) => (
            <li
              key={`${file.name}-${file.size}-${index}`}
              className="chat-input-attachment-card"
            >
              <button
                type="button"
                className="chat-input-attachment-remove"
                aria-label={`移除附件 ${file.name}`}
                onClick={() => {
                  setFiles((prev) =>
                    prev.filter((_, itemIndex) => itemIndex !== index),
                  )
                }}
              >
                ×
              </button>
              <span className="chat-input-attachment-icon" aria-hidden="true">
                {file.type.startsWith('image/') ? (
                  <ImageIcon width={30} height={30} />
                ) : (
                  <WordFileIcon width={34} height={34} />
                )}
              </span>
              <span className="chat-input-attachment-name" title={file.name}>
                {file.name}
              </span>
            </li>
          ))}
        </ul>
      )}

      <div className="chat-input-editor">
        <textarea
          ref={textareaRef}
          className="chat-input-field"
          aria-label="消息输入框"
          placeholder={recording ? '正在聆听…' : '给博学小鲤发送消息'}
          rows={1}
          value={value}
          disabled={transcribing}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault()
              submit()
            }
          }}
        />
        {recording && (
          <span className="voice-wave" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
            <span />
          </span>
        )}
      </div>

      <div className="chat-input-footer">
        <button
          className="chat-input-tool chat-input-tool--attach"
          type="button"
          aria-label="添加附件"
          disabled={disabled}
          onClick={() => fileInputRef.current?.click()}
        >
          <PlusIcon width={18} height={18} />
        </button>

        <div className="chat-input-actions">
          <button
            className="chat-input-mode"
            type="button"
            disabled
            aria-label={`当前模式 ${MODEL_LABEL}`}
            title="模型切换暂未接入"
          >
            <span>{MODEL_LABEL}</span>
            <ChevronDownIcon width={14} height={14} />
          </button>
          {speech.supported && (
            <button
              type="button"
              className={`chat-input-mic${recording ? ' chat-input-mic--on' : ''}`}
              aria-label={recording ? '停止录音' : '语音输入'}
              aria-pressed={recording}
              title={recording ? '停止录音' : '语音输入'}
              disabled={disabled && !recording}
              onClick={toggleRecording}
            >
              {recording || transcribing ? (
                <StopIcon width={18} height={18} />
              ) : (
                <MicIcon width={18} height={18} />
              )}
            </button>
          )}
          <button
            className="chat-input-send"
            type="submit"
            aria-label="发送"
            disabled={disabled || (!value.trim() && files.length === 0)}
          >
            <ArrowUpIcon width={18} height={18} />
          </button>
        </div>
      </div>

      {speech.error && (
        <p className="voice-error" role="alert">
          {speech.error}
        </p>
      )}

      {isDragOver && (
        <div className="chat-input-drop-hint" aria-hidden="true">
          松开以上传附件
        </div>
      )}
    </form>
  )
}

function _hasDraggedFiles(dataTransfer: DataTransfer | null): boolean {
  if (dataTransfer === null) {
    return false
  }
  return Array.from(dataTransfer.types).includes('Files')
}
