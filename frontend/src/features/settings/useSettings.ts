// 设置状态 Hook：订阅响应式 settings store，更新时全应用同步生效。

import { useCallback, useEffect, useSyncExternalStore } from 'react'
import type { AppSettings } from './types'
import {
  getSettingsSnapshot,
  subscribeSettings,
  updateStoredSettings,
} from './settingsStore'

export interface UseSettingsResult {
  settings: AppSettings
  updateSettings: (patch: Partial<AppSettings>) => void
}

export function useSettings(): UseSettingsResult {
  const settings = useSyncExternalStore(subscribeSettings, getSettingsSnapshot)

  useEffect(() => {
    document.documentElement.dataset.theme = settings.theme
  }, [settings.theme])

  useEffect(() => {
    document.documentElement.dataset.accent = settings.accent
  }, [settings.accent])

  const updateSettings = useCallback((patch: Partial<AppSettings>) => {
    updateStoredSettings(patch)
  }, [])

  return { settings, updateSettings }
}
