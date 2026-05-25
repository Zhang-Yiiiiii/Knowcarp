// 路由守卫：未登录重定向到 /login，非管理员访问 /admin 重定向到 /chat

import { Navigate } from 'react-router-dom'
import { useAuth } from './useAuth'

interface AuthGuardProps {
  children: React.ReactNode
  /** 是否要求管理员角色，默认 true */
  requireAdmin?: boolean
}

export function AuthGuard({ children, requireAdmin = true }: AuthGuardProps) {
  const { isAuthenticated, isAdmin } = useAuth()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (requireAdmin && !isAdmin) {
    return <Navigate to="/chat" replace />
  }

  return <>{children}</>
}
