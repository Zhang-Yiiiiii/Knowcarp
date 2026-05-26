// 管理员个人资料页 — 独立于普通用户，无密码修改
// Ref: ant-design/ant-design-pro Account Settings

import { useState } from 'react'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'
import { useToast } from '../components/toast'
import { updateUser } from '../features/auth/authStore'
import { ApiError, apiFetch } from '../api/client'

export function AdminProfilePage() {
  const { displayName, username, getToken } = useAuth()
  const { settings } = useSettings()
  const { toast } = useToast()

  const [newDisplayName, setNewDisplayName] = useState(displayName || '')
  const [loading, setLoading] = useState(false)
  const baseUrl = settings.apiBaseUrl
  const initial = (displayName || username || 'A').charAt(0).toUpperCase()

  const handleSave = async () => {
    if (!newDisplayName.trim()) {
      toast('error', '显示名不能为空')
      return
    }
    setLoading(true)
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
      setLoading(false)
    }
  }

  return (
    <div className="profile-page">
      <div className="profile-identity">
        <div className="profile-avatar">
          <span className="profile-avatar-text">{initial}</span>
        </div>
        <div className="profile-identity-info">
          <div className="profile-identity-name">
            {displayName || username}
            <span className="profile-role-badge">管理员</span>
          </div>
          <div className="profile-identity-meta">@{username} · 管理员账户</div>
        </div>
      </div>

      <div className="profile-cards">
        <div className="profile-card">
          <div className="profile-card-header">
            <h3>管理员资料</h3>
            <span className="profile-card-desc">密码通过环境变量 ADMIN_PASSWORD 配置，重启生效</span>
          </div>
          <div className="profile-card-body">
            <div className="profile-row">
              <label htmlFor="ap-username" className="profile-label">用户名</label>
              <div className="profile-control">
                <input id="ap-username" type="text" value={username || ''} disabled className="profile-input" />
                <span className="profile-hint">管理员用户名不可修改</span>
              </div>
            </div>
            <div className="profile-divider" />
            <div className="profile-row">
              <label htmlFor="ap-displayname" className="profile-label">显示名</label>
              <div className="profile-control">
                <input
                  id="ap-displayname" type="text" value={newDisplayName}
                  onChange={(e) => setNewDisplayName(e.target.value)}
                  placeholder="设置对外显示的名字" className="profile-input"
                />
                <span className="profile-hint">在前端界面展示的名字</span>
              </div>
            </div>
            <div className="profile-actions">
              <button className="profile-btn profile-btn--primary" onClick={handleSave} disabled={loading}>
                {loading ? '保存中…' : '保存修改'}
              </button>
            </div>
          </div>
        </div>

        <div className="profile-card">
          <div className="profile-card-header">
            <h3>管理功能</h3>
            <span className="profile-card-desc">系统级操作快速入口</span>
          </div>
          <div className="profile-card-body">
            <a href="/admin" className="ap-link">
              <div className="ap-link-title">管理后台</div>
              <div className="ap-link-sub">知识条目管理、审核队列、用户管理、爬虫管理</div>
            </a>
            <div className="profile-divider" />
            <a href="/admin?tab=entries" className="ap-link">
              <div className="ap-link-title">知识条目</div>
              <div className="ap-link-sub">增删改查知识库内容，审核用户贡献</div>
            </a>
            <div className="profile-divider" />
            <a href="/admin?tab=users" className="ap-link">
              <div className="ap-link-title">用户管理</div>
              <div className="ap-link-sub">查看注册用户、修改角色、禁用账号</div>
            </a>
          </div>
        </div>
      </div>
    </div>
  )
}
