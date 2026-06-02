// 设置板块的数据结构。

export type ThemeMode = 'light' | 'dark'

/**
 * 语音方案：
 * - local：浏览器原生 Web Speech API（零配置，STT 实际走浏览器厂商云）
 * - offline：后端真离线引擎（whisper.cpp 转写 + piper 合成，断网可用）
 * - api：后端代理的云端 OpenAI 兼容服务（音质最好，需配凭据）
 */
export type VoiceProvider = 'local' | 'offline' | 'api'

/** 可选的强调色主题。 */
export type AccentTheme = 'koi' | 'ocean' | 'forest' | 'violet' | 'rose'

/** 主题选项元数据，供设置页色卡展示。swatch 为预览用的 CSS 渐变。 */
export interface AccentOption {
  id: AccentTheme
  label: string
  swatch: string
}

export const ACCENT_THEMES: AccentOption[] = [
  { id: 'koi', label: '锦鲤', swatch: 'linear-gradient(135deg, #ff9c4f, #f5612f)' },
  { id: 'ocean', label: '沧海', swatch: 'linear-gradient(135deg, #22d3ee, #0ea5e9)' },
  { id: 'forest', label: '翠竹', swatch: 'linear-gradient(135deg, #34d399, #059669)' },
  { id: 'violet', label: '紫荆', swatch: 'linear-gradient(135deg, #818cf8, #8b5cf6)' },
  { id: 'rose', label: '木棉', swatch: 'linear-gradient(135deg, #fb7185, #ec4899)' },
]

const ACCENT_IDS = ACCENT_THEMES.map((theme) => theme.id)

/** 判断字符串是否为受支持的强调色主题。 */
export function isAccentTheme(value: unknown): value is AccentTheme {
  return typeof value === 'string' && (ACCENT_IDS as string[]).includes(value)
}

/** 持久化在浏览器本地的应用设置。 */
export interface AppSettings {
  /** Knowcarp 后端服务地址。 */
  apiBaseUrl: string
  /** 当前浏览器的用户标识，用于后端日志与会话归属（一期无登录）。 */
  userId: string
  /** 是否启用聊天流式输出。 */
  chatStreamEnabled: boolean
  /** 明暗模式。 */
  theme: ThemeMode
  /** 强调色主题。 */
  accent: AccentTheme
  /** 点赞通知开关。 */
  notifyLikeEnabled: boolean
  /** 收藏通知开关。 */
  notifyCollectEnabled: boolean
  /** 评论通知开关。 */
  notifyCommentEnabled: boolean
  /** 语音输入（转文字）方案：local / offline / api。 */
  voiceSttProvider: VoiceProvider
  /** 语音输出（朗读）方案：local / offline / api。 */
  voiceTtsProvider: VoiceProvider
  /** 是否在新回答完成后自动朗读（喇叭总开关），默认关闭。 */
  voiceAutoSpeak: boolean
}
