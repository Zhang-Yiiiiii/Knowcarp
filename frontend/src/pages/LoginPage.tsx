// 管理员登录页：独立页面，不套用 MainLayout（无导航栏）

import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { loginApi } from '../api/authApi'
import { ApiError } from '../api/client'
import { KoiMark } from '../components/icons'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'

export function LoginPage() {
  const { isAuthenticated, login } = useAuth()
  const { settings } = useSettings()
  const navigate = useNavigate()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  // 已登录则直接跳转
  if (isAuthenticated) {
    return <Navigate to="/chat" replace />
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')

    if (!username.trim() || !password.trim()) {
      setError('请输入用户名和密码')
      return
    }

    setLoading(true)
    try {
      const resp = await loginApi(settings.apiBaseUrl, username.trim(), password)
      const payload = parseJwtPayload(resp.access_token)
      const uname = (payload.sub as string) ?? username.trim()
      const role = (payload.role as string) ?? 'admin'
      login(resp.access_token, uname, role)
      navigate('/chat', { replace: true })
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message)
      } else {
        setError('登录失败，请检查网络连接')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-header">
          <span className="app-brand-badge" aria-hidden="true">
            <KoiMark />
          </span>
          <h1>博学小鲤</h1>
          <p>管理员登录</p>
        </div>

        <form className="login-form" onSubmit={handleSubmit}>
          {error && <div className="login-error">{error}</div>}

          <label className="login-field">
            <span>用户名</span>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              autoFocus
              disabled={loading}
            />
          </label>

          <label className="login-field">
            <span>密码</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              disabled={loading}
            />
          </label>

          <button
            type="submit"
            className="login-submit"
            disabled={loading}
          >
            {loading ? '登录中…' : '登 录'}
          </button>
        </form>
      </div>
    </div>
  )
}

/** 不验签仅解码 JWT payload，用于快速获取 username/role。 */
function parseJwtPayload(token: string): Record<string, unknown> {
  try {
    const base64Url = token.split('.')[1]
    const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/')
    const json = atob(base64)
    return JSON.parse(json) as Record<string, unknown>
  } catch {
    return {}
  }
}
