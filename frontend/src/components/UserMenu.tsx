// 用户菜单：头像 + 下拉（个人设置 / 管理后台 / 退出）
// Ref: LobeChat UserAvatar 下拉菜单交互

import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../features/auth/useAuth'
import { AdminIcon } from './icons'

export function UserMenu() {
  const { displayName, avatar, isAdmin, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])

  const initial = displayName?.charAt(0)?.toUpperCase() || 'U'

  const handleLogout = () => {
    logout()
    navigate('/chat', { replace: true })
    setOpen(false)
  }

  return (
    <div className="user-menu" ref={ref}>
      <button
        className="user-menu-trigger"
        onClick={() => setOpen(!open)}
        aria-label="用户菜单"
        title={displayName}
      >
        {avatar ? (
          <img src={avatar} alt={displayName} className="user-menu-avatar" />
        ) : (
          <span className="user-menu-initial">{initial}</span>
        )}
      </button>

      {open && (
        <div className="user-menu-dropdown">
          <div className="user-menu-dropdown-header">
            <span className="user-menu-dropdown-name">{displayName}</span>
          </div>
          <div className="user-menu-dropdown-items">
            <button
              onClick={() => { navigate('/profile'); setOpen(false) }}
              className="user-menu-item"
            >
              个人资料
            </button>
            {isAdmin && (
              <button
                onClick={() => { navigate('/admin'); setOpen(false) }}
                className="user-menu-item"
              >
                <AdminIcon width={14} height={14} />
                <span>管理后台</span>
              </button>
            )}
            <button
              onClick={handleLogout}
              className="user-menu-item user-menu-item--danger"
            >
              退出登录
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
