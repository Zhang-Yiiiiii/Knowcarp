// Vitest 全局测试环境配置：注册 jest-dom 断言，并在每个用例后清理状态。
import '@testing-library/jest-dom/vitest'
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'
import { resetNotificationStore } from '../features/notifications/notificationStore'
import { resetSettingsStore } from '../features/settings/settingsStore'

function createMemoryStorage(): Storage {
  const items = new Map<string, string>()
  return {
    get length() {
      return items.size
    },
    clear() {
      items.clear()
    },
    getItem(key: string) {
      return items.has(key) ? items.get(key)! : null
    },
    key(index: number) {
      return Array.from(items.keys())[index] ?? null
    },
    removeItem(key: string) {
      items.delete(key)
    },
    setItem(key: string, value: string) {
      items.set(key, value)
    },
  }
}

// 当前 Node/Vitest 组合可能暴露不完整 localStorage，这里补齐标准 Web Storage 方法。
if (typeof localStorage.clear !== 'function' || typeof localStorage.getItem !== 'function') {
  Object.defineProperty(globalThis, 'localStorage', {
    value: createMemoryStorage(),
    configurable: true,
  })
}

afterEach(() => {
  cleanup()
  localStorage.clear()
  resetSettingsStore()
  resetNotificationStore()
})
