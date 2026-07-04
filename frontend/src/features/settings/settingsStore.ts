// 设置存储：localStorage 持久化 + 进程内响应式 store（单一数据源）。
// useSettings 通过 useSyncExternalStore 订阅本 store，保证各板块设置一致。

import type { AppSettings } from './types'
import { isAccentTheme } from './types'
import { generateId } from '../../utils/id'

export const SETTINGS_STORAGE_KEY = 'knowcarp.settings'
const DEFAULT_API_BASE_URL = ''

/** 校验并规范化后端地址，避免把前端页面地址或相对路径当作 API 根地址。 */
export function normalizeApiBaseUrl(value: unknown): string | null {
  if (typeof value !== 'string') {
    return null
  }

  const trimmed = value.trim()
  if (!trimmed) {
    return null
  }

  if (trimmed.startsWith('/')) {
    return trimmed.replace(/\/+$/, '')
  }

  try {
    const url = new URL(trimmed)
    if (url.protocol !== 'http:' && url.protocol !== 'https:') {
      return null
    }
    if (isFrontendDevServerUrl(url)) {
      return null
    }
    return url.toString().replace(/\/+$/, '')
  } catch {
    return null
  }
}

/** 本地开发时 5173 是 Vite 前端服务，不包含后端 /posts 等接口。 */
export function isFrontendDevServerUrl(url: URL): boolean {
  return (
    url.port === '5173' &&
    (url.hostname === 'localhost' ||
      url.hostname === '127.0.0.1' ||
      url.hostname === '[::1]')
  )
}

/** 生成一份默认设置，userId 仅在首次创建时随机生成一次。 */
export function createDefaultSettings(): AppSettings {
  return {
    apiBaseUrl: DEFAULT_API_BASE_URL,
    userId: generateId('游客'),
    chatStreamEnabled: false,
    theme: 'light',
    accent: 'koi',
    notifyLikeEnabled: true,
    notifyCollectEnabled: true,
    notifyCommentEnabled: true,
    // 经实测对比：STT 浏览器原生最跟手（真流式），TTS 云端音质最佳，故默认这一组合。
    voiceSttProvider: 'local',
    voiceTtsProvider: 'api',
    voiceAutoSpeak: false,
  }
}

/** 校验并规范化语音方案值，非法值回退到 fallback。 */
function normalizeVoiceProvider(value: unknown, fallback: 'local' | 'offline' | 'api') {
  return value === 'api' || value === 'offline' || value === 'local' ? value : fallback
}

/** 读取原始设置串，localStorage 不可用时返回 null。 */
function readRawSettings(): string | null {
  try {
    return localStorage.getItem(SETTINGS_STORAGE_KEY)
  } catch {
    return null
  }
}

/** 从 localStorage 读取设置，缺失或损坏时回退到默认值并补写。 */
export function loadSettings(): AppSettings {
  const defaults = createDefaultSettings()
  const raw = readRawSettings()

  if (raw === null) {
    saveSettings(defaults)
    return defaults
  }

  try {
    // legacyVoiceProvider：旧版单一 voiceProvider 字段，已拆分，仅用于迁移兜底。
    const parsed = JSON.parse(raw) as Partial<AppSettings> & {
      voiceProvider?: unknown
    }
    return {
      apiBaseUrl: normalizeApiBaseUrl(parsed.apiBaseUrl) ?? defaults.apiBaseUrl,
      userId:
        typeof parsed.userId === 'string' && parsed.userId.trim()
          ? parsed.userId
          : defaults.userId,
      chatStreamEnabled: parsed.chatStreamEnabled === true,
      theme: parsed.theme === 'dark' ? 'dark' : 'light',
      accent: isAccentTheme(parsed.accent) ? parsed.accent : defaults.accent,
      // 通知偏好：旧数据缺失 key 时回填 true（只有明确 false 才关闭）
      notifyLikeEnabled: parsed.notifyLikeEnabled !== false,
      notifyCollectEnabled: parsed.notifyCollectEnabled !== false,
      notifyCommentEnabled: parsed.notifyCommentEnabled !== false,
      // 兼容旧版单一 voiceProvider：缺新键时用旧值给两档兜底。
      voiceSttProvider: normalizeVoiceProvider(
        parsed.voiceSttProvider,
        normalizeVoiceProvider(parsed.voiceProvider, 'local'),
      ),
      voiceTtsProvider: normalizeVoiceProvider(
        parsed.voiceTtsProvider,
        normalizeVoiceProvider(parsed.voiceProvider, 'local'),
      ),
      voiceAutoSpeak: parsed.voiceAutoSpeak === true,
    }
  } catch {
    return defaults
  }
}

/** 把设置写入 localStorage，localStorage 不可用时静默降级。 */
export function saveSettings(settings: AppSettings): void {
  try {
    localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings))
  } catch {
    // 隐私模式等场景下 localStorage 可能不可写，忽略即可。
  }
}

// ---------- 响应式 store ----------

let currentSettings: AppSettings | null = null
const listeners = new Set<() => void>()

/** 惰性加载当前设置快照。 */
function ensureLoaded(): AppSettings {
  if (currentSettings === null) {
    currentSettings = loadSettings()
  }
  return currentSettings
}

/** useSyncExternalStore 的快照读取：未更新时返回同一引用。 */
export function getSettingsSnapshot(): AppSettings {
  return ensureLoaded()
}

/** useSyncExternalStore 的订阅注册，返回取消订阅函数。 */
export function subscribeSettings(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** 更新设置：合并补丁、持久化、并通知所有订阅者。 */
export function updateStoredSettings(patch: Partial<AppSettings>): void {
  const next = { ...ensureLoaded(), ...patch }
  currentSettings = next
  saveSettings(next)
  for (const listener of listeners) {
    listener()
  }
}

/** 重置进程内 store（仅供测试隔离使用）。 */
export function resetSettingsStore(): void {
  currentSettings = null
  listeners.clear()
}
