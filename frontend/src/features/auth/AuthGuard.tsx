// 路由守卫：未登录 → /login，非管理员访问 /admin → /chat
// Ref: fastapi/full-stack-fastapi-template beforeLoad pattern

import { Navigate } from 'react-router-dom'
import { useAuth } from './useAuth'

interface AuthGuardProps {
  children: React.ReactNode
  requireAdmin?: boolean
}

export function AuthGuard({ children, requireAdmin = false }: AuthGuardProps) {
  const { isAuthenticated, isAdmin } = useAuth()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (requireAdmin && !isAdmin) {
    return <Navigate to="/chat" replace />
  }

  return <>{children}</>
}
