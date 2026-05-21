// Vitest 全局测试环境配置：注册 jest-dom 断言，并在每个用例后清理状态。
import '@testing-library/jest-dom/vitest'
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'
import { resetSettingsStore } from '../features/settings/settingsStore'

afterEach(() => {
  cleanup()
  localStorage.clear()
  resetSettingsStore()
})
