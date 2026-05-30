// 聊天输入框：支持 Enter 发送、Shift+Enter 换行，以及语音输入（麦克风）。
// 内部维护输入文本；父组件可通过 `prefill` 注入文本（如排行榜回填）。
// 语音方案（本地 / API）由 voiceProvider 决定，见 voice/useSpeechToText。

import { useEffect, useRef, useState } from 'react'
import { MicIcon, SendIcon, StopIcon } from '../../components/icons'
import type { VoiceProvider } from '../settings/types'
import { useSpeechToText } from './voice/useSpeechToText'

interface ChatInputProps {
  disabled: boolean
  onSend: (content: string) => void
  /** 外部塞入的预填文本；变化时覆盖当前输入框并聚焦。null 表示不预填。 */
  prefill?: { value: string; nonce: number } | null
  /** 语音输入方案：local（浏览器原生）/ offline（本机模型）/ api（后端云端）。 */
  sttProvider: VoiceProvider
  /** 后端地址，offline/api 方案上传转写用。 */
  apiBaseUrl: string
}

export function ChatInput({
  disabled,
  onSend,
  prefill,
  sttProvider,
  apiBaseUrl,
}: ChatInputProps) {
  const [value, setValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const lastNonceRef = useRef<number | null>(null)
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
    if (!content || disabled) {
      return
    }
    onSend(content)
    setValue('')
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
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <div className="chat-input-area">
        <textarea
          ref={textareaRef}
          className="chat-input-field"
          aria-label="消息输入框"
          placeholder={
            recording
              ? '正在聆听…'
              : '输入校园生活问题，Enter 发送，Shift+Enter 换行'
          }
          rows={2}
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
        disabled={disabled || !value.trim()}
      >
        <SendIcon width={18} height={18} />
        <span>发送</span>
      </button>

      {speech.error && (
        <p className="voice-error" role="alert">
          {speech.error}
        </p>
      )}
    </form>
  )
}
