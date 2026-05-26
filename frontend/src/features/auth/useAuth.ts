// 认证操作 hook：login / logout / isAuthenticated / isAdmin

import { useCallback, useSyncExternalStore } from 'react'
import {
  type AuthState,
  clearAuth,
  getAuthSnapshot,
  setAuth,
  subscribeAuth,
} from './authStore'

export function useAuth() {
  const state = useSyncExternalStore<AuthState>(subscribeAuth, getAuthSnapshot)

  const isAuthenticated = state.token !== null
  const isAdmin = state.role === 'admin'

  const login = useCallback((token: string, username: string, role: string) => {
    setAuth(token, username, role)
  }, [])

  const logout = useCallback(() => {
    clearAuth()
  }, [])

  return { ...state, isAuthenticated, isAdmin, login, logout } as const
}
