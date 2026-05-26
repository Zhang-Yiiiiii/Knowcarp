// 个人资料页：修改显示名 + 修改密码

import { useState } from 'react'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'
import { useToast } from '../components/toast'
import { updateUser } from '../features/auth/authStore'
import { ApiError, apiFetch } from '../api/client'

export function ProfilePage() {
  const { displayName, username, getToken } = useAuth()
  const { settings } = useSettings()
  const { toast } = useToast()

  const [newDisplayName, setNewDisplayName] = useState(displayName || '')
  const [profileLoading, setProfileLoading] = useState(false)

  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [pwLoading, setPwLoading] = useState(false)

  const baseUrl = settings.apiBaseUrl

  const handleProfileSave = async () => {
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
      <h2>个人资料</h2>

      <section className="profile-section">
        <h3>基本资料</h3>
        <div className="profile-field">
          <label>用户名</label>
          <input type="text" value={username || ''} disabled />
          <span className="profile-hint">用户名不可修改</span>
        </div>
        <div className="profile-field">
          <label>显示名</label>
          <input
            type="text"
            value={newDisplayName}
            onChange={(e) => setNewDisplayName(e.target.value)}
            placeholder="设置显示名"
          />
        </div>
        <button
          className="profile-btn"
          onClick={handleProfileSave}
          disabled={profileLoading}
        >
          {profileLoading ? '保存中…' : '保存'}
        </button>
      </section>

      <section className="profile-section">
        <h3>修改密码</h3>
        <div className="profile-field">
          <label>旧密码</label>
          <input
            type="password"
            value={oldPassword}
            onChange={(e) => setOldPassword(e.target.value)}
            autoComplete="current-password"
          />
        </div>
        <div className="profile-field">
          <label>新密码</label>
          <input
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="至少 6 位"
            autoComplete="new-password"
          />
        </div>
        <button
          className="profile-btn"
          onClick={handlePasswordChange}
          disabled={pwLoading}
        >
          {pwLoading ? '修改中…' : '修改密码'}
        </button>
      </section>
    </div>
  )
}
