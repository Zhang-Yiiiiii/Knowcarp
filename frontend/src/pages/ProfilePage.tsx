// 个人资料页 — 卡片分区布局
// Ref: ant-design/ant-design-pro Account Settings (BaseView + SecurityView)
// Ref: lobehub/lobe-chat settings card pattern

import { useState } from 'react'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'
import { useToast } from '../components/toast'
import { updateUser } from '../features/auth/authStore'
import { ApiError, apiFetch } from '../api/client'

export function ProfilePage() {
  const { displayName, username, isAdmin, getToken } = useAuth()
  const { settings } = useSettings()
  const { toast } = useToast()

  const [newDisplayName, setNewDisplayName] = useState(displayName || '')
  const [profileLoading, setProfileLoading] = useState(false)

  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [pwLoading, setPwLoading] = useState(false)

  const baseUrl = settings.apiBaseUrl
  const initial = (displayName || username || 'U').charAt(0).toUpperCase()

  const handleProfileSave = async () => {
    if (!newDisplayName.trim()) {
      toast('error', '显示名不能为空')
      return
    }
    setProfileLoading(true)
    try {
      const token = getToken()
      await apiFetch(baseUrl, '/users/me', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify({ display_name: newDisplayName.trim() }),
      })
      updateUser({ displayName: newDisplayName.trim() })
      toast('success', '资料已更新')
    } catch (err) {
      toast('error', err instanceof ApiError ? err.message : '更新失败')
    } finally {
      setProfileLoading(false)
    }
  }

  const handlePasswordChange = async () => {
    if (!oldPassword) {
      toast('error', '请输入旧密码')
      return
    }
    if (newPassword.length < 6) {
      toast('error', '新密码至少需要 6 个字符')
      return
    }
    setPwLoading(true)
    try {
      const token = getToken()
      await apiFetch(baseUrl, '/users/me/password', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
      })
      toast('success', '密码已更新')
      setOldPassword('')
      setNewPassword('')
    } catch (err) {
      toast('error', err instanceof ApiError ? err.message : '修改失败')
    } finally {
      setPwLoading(false)
    }
  }

  return (
    <div className="profile-page">
      {/* 用户身份卡 — Ref: ant-design-pro AccountSettings avatar area */}
      <div className="profile-identity">
        <div className="profile-avatar">
          <span className="profile-avatar-text">{initial}</span>
        </div>
        <div className="profile-identity-info">
          <div className="profile-identity-name">
            {displayName || username}
            {isAdmin && <span className="profile-role-badge">管理员</span>}
          </div>
          <div className="profile-identity-meta">@{username}</div>
        </div>
      </div>

      {/* 卡片区 — 宽屏双列 */}
      <div className="profile-cards">

      {/* 基本资料 — Ref: ant-design-pro BaseView */}
      <div className="profile-card">
        <div className="profile-card-header">
          <h3>基本资料</h3>
          <span className="profile-card-desc">修改你的公开显示信息</span>
        </div>
        <div className="profile-card-body">
          <div className="profile-row">
            <label htmlFor="profile-username" className="profile-label">用户名</label>
            <div className="profile-control">
              <input id="profile-username" type="text" value={username || ''} disabled className="profile-input" />
              <span className="profile-hint">用户名注册后不可修改</span>
            </div>
          </div>
          <div className="profile-divider" />
          <div className="profile-row">
            <label htmlFor="profile-displayname" className="profile-label">显示名</label>
            <div className="profile-control">
              <input
                id="profile-displayname"
                type="text"
                value={newDisplayName}
                onChange={(e) => setNewDisplayName(e.target.value)}
                placeholder="设置你的显示名"
                className="profile-input"
              />
              <span className="profile-hint">在其他用户面前展示的名字</span>
            </div>
          </div>
          <div className="profile-actions">
            <button className="profile-btn profile-btn--primary" onClick={handleProfileSave} disabled={profileLoading}>
              {profileLoading ? '保存中…' : '保存修改'}
            </button>
          </div>
        </div>
      </div>

      {/* 安全设置 — Ref: ant-design-pro SecurityView */}
      <div className="profile-card">
        <div className="profile-card-header">
          <h3>安全设置</h3>
          <span className="profile-card-desc">修改你的登录密码</span>
        </div>
        <div className="profile-card-body">
          <div className="profile-row">
            <label htmlFor="profile-oldpw" className="profile-label">旧密码</label>
            <div className="profile-control">
              <input
                id="profile-oldpw"
                type="password"
                value={oldPassword}
                onChange={(e) => setOldPassword(e.target.value)}
                placeholder="输入当前密码"
                autoComplete="current-password"
                className="profile-input"
              />
            </div>
          </div>
          <div className="profile-divider" />
          <div className="profile-row">
            <label htmlFor="profile-newpw" className="profile-label">新密码</label>
            <div className="profile-control">
              <input
                id="profile-newpw"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="至少 6 位字符"
                autoComplete="new-password"
                className="profile-input"
              />
              <span className="profile-hint">密码长度至少 6 个字符</span>
            </div>
          </div>
          <div className="profile-actions">
            <button className="profile-btn" onClick={handlePasswordChange} disabled={pwLoading}>
              {pwLoading ? '修改中…' : '修改密码'}
            </button>
          </div>
        </div>
      </div>
      </div>{/* /profile-cards */}
    </div>
  )
}
