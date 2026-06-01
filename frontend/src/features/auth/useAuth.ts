// 认证操作 hook：login / register / logout + 状态派生
// Ref: LobeChat useUserStore selectors pattern

import { useCallback, useSyncExternalStore } from 'react'
import type { User } from './authStore'
import {
  getAuthSnapshot,
  getToken,
  login as doLogin,
  logout as doLogout,
  subscribeAuth,
} from './authStore'
import { loginApi, registerApi } from '../../api/authApi'
import { useSettings } from '../settings/useSettings'

export function useAuth() {
  const { settings } = useSettings()
  const { token, user } = useSyncExternalStore(subscribeAuth, getAuthSnapshot)

  const isAuthenticated = token !== null
  const isAdmin = user?.role === 'admin'

  return {
    token,
    user,
    isAuthenticated,
    isAdmin,

    // 派生字段 (对齐 LobeChat userProfileSelectors)
    userId: user?.id ?? null,
    username: user?.username ?? null,
    displayName: user?.displayName || user?.username || '游客',
    avatar: user?.avatar || '',

    /** 登录：调用后端 → 存入 store */
    login: useCallback(async (username: string, password: string) => {
      const res = await loginApi(settings.apiBaseUrl, username, password)
      doLogin(res.access_token, res.refresh_token, res.user)
    }, [settings.apiBaseUrl]),

    /** 注册：调用后端 → 自动登录 */
    register: useCallback(async (
      username: string, password: string, displayName?: string,
    ) => {
      const res = await registerApi(settings.apiBaseUrl, username, password, displayName)
      doLogin(res.access_token, res.refresh_token, res.user)
    }, [settings.apiBaseUrl]),

    logout: useCallback(() => {
      doLogout()
    }, []),

    /** 读取当前 token（非响应式，供 API 调用使用）。 */
    getToken,
  } as const
}

// Re-export User type for convenience
export type { User }
