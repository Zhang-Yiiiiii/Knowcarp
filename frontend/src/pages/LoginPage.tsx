// 登录页 — 用户和管理员共用
// Ref: ant-design/pro-components LoginForm 布局

import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { adminLoginApi } from '../api/adminApi'
import { ApiError } from '../api/client'
import { KoiMark } from '../components/icons'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'
import { login as setAuth } from '../features/auth/authStore'

export function LoginPage({ adminRedirect = false }: { adminRedirect?: boolean }) {
  const { isAuthenticated, isAdmin, login } = useAuth()
  const { settings } = useSettings()
  const navigate = useNavigate()
  const redirectTo = adminRedirect ? '/admin' : '/chat'

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [expiredHint, setExpiredHint] = useState<string>('')

  useEffect(() => {
    try {
      const reason = sessionStorage.getItem('knowcarp.auth.expiredReason')
      if (reason) {
        setExpiredHint(reason === 'forbidden' ? '账号无管理员权限，请用管理员账号登录。' : '登录态已失效，请重新登录。')
        sessionStorage.removeItem('knowcarp.auth.expiredReason')
      }
    } catch { /* ignore */ }
  }, [])

  // 管理员登录页：已经是管理员则直接进，否则允许重新登录
  if (adminRedirect && isAdmin) {
    return <Navigate to="/admin" replace />
  }
  if (!adminRedirect && isAuthenticated) {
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
      if (adminRedirect) {
        // 管理员登录走独立接口 POST /admin/login
        const baseUrl = settings.apiBaseUrl
        const resp = await adminLoginApi(baseUrl, username.trim(), password)
        const payload = JSON.parse(atob(resp.access_token.split('.')[1]))
        setAuth(resp.access_token, {
          id: parseInt(payload.sub) || 0,
          username: payload.username || username.trim(),
          displayName: '管理员',
          avatar: '', role: 'admin', createdAt: '',
        })
      } else {
        await login(username.trim(), password)
      }
      navigate(redirectTo, { replace: true })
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
    <div className={`login-page${adminRedirect ? ' login-page--admin' : ''}`}>
      <div className={`login-card${adminRedirect ? ' login-card--admin' : ''}`}>
        {adminRedirect && <div className="login-admin-banner">管理后台</div>}
        <div className="login-header">
          <span className="app-brand-badge" aria-hidden="true">
            <KoiMark />
          </span>
          <h1>博学小鲤</h1>
          <p>{adminRedirect ? '管理员登录' : '欢迎回来'}</p>
        </div>

        <form className="login-form" onSubmit={handleSubmit}>
          {expiredHint && !error && <div className="login-error">{expiredHint}</div>}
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

          <button type="submit" className="login-submit" disabled={loading}>
            {loading ? '登录中…' : '登 录'}
          </button>
        </form>

        {!adminRedirect && (
          <div className="login-footer">
            没有账户？
            <Link to="/register" className="login-link">立即注册</Link>
          </div>
        )}
      </div>
    </div>
  )
}
