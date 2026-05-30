import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  SETTINGS_STORAGE_KEY,
  createDefaultSettings,
  getSettingsSnapshot,
  loadSettings,
  saveSettings,
  subscribeSettings,
  updateStoredSettings,
} from './settingsStore'

beforeEach(() => {
  localStorage.clear()
})

describe('settingsStore', () => {
  it('首次加载返回默认设置并写入 localStorage', () => {
    const settings = loadSettings()

    expect(settings.apiBaseUrl).toBe('http://127.0.0.1:8011')
    expect(settings.chatStreamEnabled).toBe(false)
    expect(settings.theme).toBe('light')
    expect(settings.accent).toBe('koi')
    // 默认语音组合：STT 浏览器原生最跟手，TTS 云端音质最佳。
    expect(settings.voiceSttProvider).toBe('local')
    expect(settings.voiceTtsProvider).toBe('api')
    expect(settings.voiceAutoSpeak).toBe(false)
    expect(settings.userId).toBeTruthy()
    expect(localStorage.getItem(SETTINGS_STORAGE_KEY)).not.toBeNull()
  })

  it('保存并读回自定义主题色，无效值回退默认', () => {
    saveSettings({ ...createDefaultSettings(), accent: 'ocean' })
    expect(loadSettings().accent).toBe('ocean')

    localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({ accent: 'rainbow' }),
    )
    expect(loadSettings().accent).toBe('koi')
  })

  it('保存后能读回相同的设置', () => {
    const custom = {
      ...createDefaultSettings(),
      apiBaseUrl: 'http://192.168.1.2:9000',
      chatStreamEnabled: true,
      theme: 'dark' as const,
    }
    saveSettings(custom)

    const loaded = loadSettings()

    expect(loaded.apiBaseUrl).toBe('http://192.168.1.2:9000')
    expect(loaded.chatStreamEnabled).toBe(true)
    expect(loaded.theme).toBe('dark')
    expect(loaded.userId).toBe(custom.userId)
  })

  it('读取到相对后端地址时回退默认服务地址', () => {
    localStorage.setItem(
      SETTINGS_STORAGE_KEY,
      JSON.stringify({
        ...createDefaultSettings(),
        apiBaseUrl: '/api',
      }),
    )

    const settings = loadSettings()

    expect(settings.apiBaseUrl).toBe('http://127.0.0.1:8011')
  })

  it('数据损坏时回退到默认设置', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEY, '{ 损坏的 json')

    const settings = loadSettings()

    expect(settings.apiBaseUrl).toBe('http://127.0.0.1:8011')
  })
})

describe('settings 响应式 store', () => {
  it('updateStoredSettings 更新快照并通知订阅者', () => {
    const listener = vi.fn()
    const unsubscribe = subscribeSettings(listener)

    updateStoredSettings({ theme: 'dark' })

    expect(listener).toHaveBeenCalledTimes(1)
    expect(getSettingsSnapshot().theme).toBe('dark')
    unsubscribe()
  })

  it('更新聊天流式开关后快照同步变化', () => {
    updateStoredSettings({ chatStreamEnabled: true })

    expect(getSettingsSnapshot().chatStreamEnabled).toBe(true)
  })

  it('未更新时快照保持同一引用', () => {
    expect(getSettingsSnapshot()).toBe(getSettingsSnapshot())
  })

  it('取消订阅后不再收到通知', () => {
    const listener = vi.fn()
    const unsubscribe = subscribeSettings(listener)
    unsubscribe()

    updateStoredSettings({ theme: 'dark' })

    expect(listener).not.toHaveBeenCalled()
  })
})
