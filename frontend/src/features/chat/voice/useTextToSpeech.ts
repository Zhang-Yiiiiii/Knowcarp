// 文字转语音 Hook：封装「本地（浏览器 speechSynthesis）」与「API（后端代理云端）」两条路径。
//
// 用 speakingId 标记当前正在朗读的消息，供每条气泡的喇叭按钮做「播放/停止」切换；
// 同一时刻只播一条，开始新的会先停掉旧的。

import { useCallback, useEffect, useRef, useState } from 'react'
import type { VoiceProvider } from '../../settings/types'
import { synthesizeSpeech, voiceEndpoints } from './api'

export interface UseTextToSpeechResult {
  supported: boolean
  /** 当前正在朗读的消息 id；null 表示没有在朗读。 */
  speakingId: string | null
  speak: (id: string, text: string) => void
  stop: () => void
}

/** 把 Markdown 粗略转为适合朗读的纯文本（去掉符号噪声）。 */
export function stripMarkdownForSpeech(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, '') // 代码块整体去掉
    .replace(/`([^`]+)`/g, '$1') // 行内代码
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '') // 图片
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1') // 链接保留文字
    .replace(/^#{1,6}\s+/gm, '') // 标题井号
    .replace(/[*_~>#-]/g, ' ') // 其余强调/引用/列表符号
    .replace(/\s+/g, ' ')
    .trim()
}

function localSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

/** 选一个中文嗓音，没有则返回 null 用默认嗓音。 */
function pickChineseVoice(): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis.getVoices()
  return (
    voices.find((v) => v.lang?.toLowerCase().startsWith('zh')) ?? null
  )
}

export function useTextToSpeech(
  provider: VoiceProvider,
  apiBaseUrl: string,
): UseTextToSpeechResult {
  const [speakingId, setSpeakingId] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  // 自增令牌：异步合成返回时若已发起新的朗读/停止，丢弃过期结果。
  const tokenRef = useRef(0)

  const supported = provider === 'local' ? localSupported() : true

  const stop = useCallback(() => {
    tokenRef.current += 1
    if (localSupported()) {
      window.speechSynthesis.cancel()
    }
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.src = ''
      audioRef.current = null
    }
    setSpeakingId(null)
  }, [])

  const speakLocal = useCallback((id: string, text: string) => {
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'zh-CN'
    const voice = pickChineseVoice()
    if (voice) {
      utterance.voice = voice
    }
    utterance.onend = () => setSpeakingId((cur) => (cur === id ? null : cur))
    utterance.onerror = () => setSpeakingId((cur) => (cur === id ? null : cur))
    window.speechSynthesis.speak(utterance)
    setSpeakingId(id)
  }, [])

  const speakApi = useCallback(
    async (id: string, text: string, token: number) => {
      try {
        const blob = await synthesizeSpeech(
          apiBaseUrl,
          voiceEndpoints(provider).speech,
          text,
        )
        if (token !== tokenRef.current) {
          return // 已被新的朗读/停止取代
        }
        const audio = new Audio(URL.createObjectURL(blob))
        audioRef.current = audio
        audio.onended = () => setSpeakingId((cur) => (cur === id ? null : cur))
        audio.onerror = () => setSpeakingId((cur) => (cur === id ? null : cur))
        void audio.play()
        setSpeakingId(id)
      } catch {
        setSpeakingId((cur) => (cur === id ? null : cur))
      }
    },
    [apiBaseUrl, provider],
  )

  const speak = useCallback(
    (id: string, text: string) => {
      const trimmed = text.trim()
      if (!trimmed) {
        return
      }
      stop() // 先停掉正在播的（并 +1 token）
      const token = tokenRef.current
      if (provider === 'local') {
        if (!localSupported()) {
          return
        }
        speakLocal(id, trimmed)
      } else {
        setSpeakingId(id)
        void speakApi(id, trimmed, token)
      }
    },
    [provider, speakApi, speakLocal, stop],
  )

  useEffect(() => {
    return () => {
      if (localSupported()) {
        window.speechSynthesis.cancel()
      }
      if (audioRef.current) {
        audioRef.current.pause()
        audioRef.current = null
      }
    }
  }, [])

  return { supported, speakingId, speak, stop }
}
