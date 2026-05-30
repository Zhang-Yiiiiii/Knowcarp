// 语音转文字 Hook：封装「本地（浏览器 Web Speech API）」与「API（后端代理云端）」两条路径。
//
// - 本地：webkitSpeechRecognition，连续 + 实时（interim）结果，逐字回填输入框；
//   每出一段新文字重置 3 秒静默计时器，静默超时自动停。
// - API：MediaRecorder 录音 + AnalyserNode RMS 静默检测（说过话后静默 3 秒自动停）；
//   停止后整段上传 /voice/transcribe 转写，再一次性回填（无逐字效果）。
//
// 两条路径都支持手动「停止录音」。浏览器 API 重的部分以手动验证为主。

import { useCallback, useEffect, useRef, useState } from 'react'
import type { VoiceProvider } from '../../settings/types'
import { transcribeAudio, voiceEndpoints } from './api'

const DEFAULT_SILENCE_MS = 3000
// RMS 低于此阈值视为静默（经验值，0~1 归一化振幅）。
const SILENCE_RMS_THRESHOLD = 0.012

export interface UseSpeechToTextOptions {
  provider: VoiceProvider
  apiBaseUrl: string
  /** 静默多久自动停止（毫秒），默认 3000。 */
  silenceMs?: number
  /** 识别出文字时回调；isFinal=false 为实时中间结果（仅本地有）。 */
  onTranscript: (text: string, isFinal: boolean) => void
}

export interface UseSpeechToTextResult {
  /** 当前环境是否支持所选方案的录音能力。 */
  supported: boolean
  /** 是否正在录音。 */
  isRecording: boolean
  /** API 方案下是否正在上传转写。 */
  isTranscribing: boolean
  error: string | null
  start: () => void
  stop: () => void
}

interface SpeechRecognitionAlternativeLike {
  transcript: string
}
interface SpeechRecognitionResultLike {
  isFinal: boolean
  readonly length: number
  [index: number]: SpeechRecognitionAlternativeLike
}
interface SpeechRecognitionEventLike {
  resultIndex: number
  results: {
    readonly length: number
    [index: number]: SpeechRecognitionResultLike
  }
}
interface SpeechRecognitionErrorEventLike {
  error?: string
}
interface SpeechRecognitionLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike

interface VoiceWindow {
  SpeechRecognition?: SpeechRecognitionCtor
  webkitSpeechRecognition?: SpeechRecognitionCtor
  webkitAudioContext?: typeof AudioContext
}

function voiceWindow(): VoiceWindow & Window {
  return window as unknown as VoiceWindow & Window
}

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') {
    return null
  }
  const w = voiceWindow()
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

function localSupported(): boolean {
  return getSpeechRecognitionCtor() !== null
}

function apiSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.MediaRecorder !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia
  )
}

export function useSpeechToText({
  provider,
  apiBaseUrl,
  silenceMs = DEFAULT_SILENCE_MS,
  onTranscript,
}: UseSpeechToTextOptions): UseSpeechToTextResult {
  const [isRecording, setIsRecording] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const audioCtxRef = useRef<AudioContext | null>(null)
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const rafRef = useRef<number | null>(null)
  const chunksRef = useRef<Blob[]>([])
  // offline 分块流式：标记是否已有一次中间转写在飞，避免并发重复请求。
  const interimInFlightRef = useRef(false)
  // 把最新的回调放进 ref，避免重建事件处理器时丢回调。
  const onTranscriptRef = useRef(onTranscript)
  useEffect(() => {
    onTranscriptRef.current = onTranscript
  }, [onTranscript])

  const supported = provider === 'local' ? localSupported() : apiSupported()

  const clearSilenceTimer = useCallback(() => {
    if (silenceTimerRef.current !== null) {
      clearTimeout(silenceTimerRef.current)
      silenceTimerRef.current = null
    }
  }, [])

  // 真正释放所有录音资源（流 / 上下文 / 计时器）。
  const teardown = useCallback(() => {
    clearSilenceTimer()
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current)
      rafRef.current = null
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop())
      mediaStreamRef.current = null
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {})
      audioCtxRef.current = null
    }
  }, [clearSilenceTimer])

  const stop = useCallback(() => {
    if (provider === 'local') {
      recognitionRef.current?.stop()
    } else {
      const recorder = mediaRecorderRef.current
      if (recorder && recorder.state !== 'inactive') {
        recorder.stop() // 触发 onstop → 转写
      }
    }
  }, [provider])

  // ---------- 本地：Web Speech API ----------
  const startLocal = useCallback(() => {
    const Ctor = getSpeechRecognitionCtor()
    if (!Ctor) {
      setError('当前浏览器不支持本地语音识别，请改用 API 方案或更换浏览器。')
      return
    }
    const recognition = new Ctor()
    recognition.lang = 'zh-CN'
    recognition.continuous = true
    recognition.interimResults = true

    let finalText = ''

    const armSilence = () => {
      clearSilenceTimer()
      silenceTimerRef.current = setTimeout(() => {
        recognition.stop()
      }, silenceMs)
    }

    recognition.onresult = (event: SpeechRecognitionEventLike) => {
      let interim = ''
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i]
        const transcript = result[0]?.transcript ?? ''
        if (result.isFinal) {
          finalText += transcript
        } else {
          interim += transcript
        }
      }
      onTranscriptRef.current((finalText + interim).trim(), false)
      armSilence()
    }

    recognition.onerror = (event: SpeechRecognitionErrorEventLike) => {
      // no-speech / aborted 是正常停止，不当错误提示。
      if (event?.error && event.error !== 'no-speech' && event.error !== 'aborted') {
        setError(`语音识别出错：${event.error}`)
      }
    }

    recognition.onend = () => {
      clearSilenceTimer()
      recognitionRef.current = null
      setIsRecording(false)
      onTranscriptRef.current(finalText.trim(), true)
    }

    recognitionRef.current = recognition
    setError(null)
    setIsRecording(true)
    try {
      recognition.start()
      armSilence()
    } catch {
      setError('无法启动语音识别。')
      setIsRecording(false)
    }
  }, [clearSilenceTimer, silenceMs])

  // ---------- API：MediaRecorder + 静默检测 ----------
  const startApi = useCallback(async () => {
    if (!apiSupported()) {
      setError('当前浏览器不支持录音。')
      return
    }
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      setError('无法访问麦克风，请检查浏览器权限。')
      return
    }
    mediaStreamRef.current = stream

    const recorder = new MediaRecorder(stream)
    mediaRecorderRef.current = recorder
    chunksRef.current = []

    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        chunksRef.current.push(event.data)
      }
      // offline 分块流式：录音中每收到一个分片，就把「累积到此刻」的音频送去转写，
      // 把中间结果实时回填输入框（边说边出字）。串行化（interimInFlightRef）避免并发，
      // 上传失败/解码失败直接忽略——按停止时 onstop 会对完整音频再转写一次出最终结果。
      // 仅 offline 走流式：api 云端按分片重复转写会产生额外费用。
      if (
        provider === 'offline' &&
        recorder.state === 'recording' &&
        !interimInFlightRef.current &&
        chunksRef.current.length > 0
      ) {
        interimInFlightRef.current = true
        const partial = new Blob(chunksRef.current, {
          type: recorder.mimeType || 'audio/webm',
        })
        void transcribeAudio(apiBaseUrl, voiceEndpoints(provider).transcribe, partial)
          .then((text) => {
            if (recorder.state === 'recording') {
              onTranscriptRef.current(text.trim(), false)
            }
          })
          .catch(() => {})
          .finally(() => {
            interimInFlightRef.current = false
          })
      }
    }

    recorder.onstop = async () => {
      teardown()
      setIsRecording(false)
      const blob = new Blob(chunksRef.current, {
        type: recorder.mimeType || 'audio/webm',
      })
      mediaRecorderRef.current = null
      if (blob.size === 0) {
        return
      }
      setIsTranscribing(true)
      try {
        const text = await transcribeAudio(
          apiBaseUrl,
          voiceEndpoints(provider).transcribe,
          blob,
        )
        onTranscriptRef.current(text.trim(), true)
      } catch (err) {
        setError(err instanceof Error ? err.message : '语音转写失败。')
      } finally {
        setIsTranscribing(false)
      }
    }

    // 静默检测：说过话后连续静默 silenceMs 自动停。
    const AudioCtx = window.AudioContext ?? voiceWindow().webkitAudioContext
    if (!AudioCtx) {
      setError('当前浏览器不支持音频分析。')
      return
    }
    const audioCtx = new AudioCtx()
    audioCtxRef.current = audioCtx
    const source = audioCtx.createMediaStreamSource(stream)
    const analyser = audioCtx.createAnalyser()
    analyser.fftSize = 2048
    source.connect(analyser)
    const buffer = new Float32Array(analyser.fftSize)
    let hasSpoken = false

    const monitor = () => {
      analyser.getFloatTimeDomainData(buffer)
      let sumSquares = 0
      for (let i = 0; i < buffer.length; i += 1) {
        sumSquares += buffer[i] * buffer[i]
      }
      const rms = Math.sqrt(sumSquares / buffer.length)
      if (rms > SILENCE_RMS_THRESHOLD) {
        hasSpoken = true
        clearSilenceTimer()
      } else if (hasSpoken && silenceTimerRef.current === null) {
        silenceTimerRef.current = setTimeout(() => stop(), silenceMs)
      }
      rafRef.current = requestAnimationFrame(monitor)
    }

    setError(null)
    setIsRecording(true)
    interimInFlightRef.current = false
    // offline 用 2s 时间片触发周期性 ondataavailable 做分块流式；api 录完一整段再转。
    recorder.start(provider === 'offline' ? 2000 : undefined)
    rafRef.current = requestAnimationFrame(monitor)
  }, [apiBaseUrl, clearSilenceTimer, provider, silenceMs, stop, teardown])

  const start = useCallback(() => {
    if (isRecording) {
      return
    }
    if (provider === 'local') {
      startLocal()
    } else {
      void startApi()
    }
  }, [isRecording, provider, startApi, startLocal])

  // 卸载时清理，避免麦克风一直占用。
  useEffect(() => {
    return () => {
      recognitionRef.current?.abort()
      const recorder = mediaRecorderRef.current
      if (recorder && recorder.state !== 'inactive') {
        recorder.stop()
      }
      teardown()
    }
  }, [teardown])

  return { supported, isRecording, isTranscribing, error, start, stop }
}
