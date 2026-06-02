// 主界面骨架：顶部导航栏（品牌 + 板块切换 + 管理后台入口 + 消息铃铛 + 用户菜单 + 主题切换）+ 下方内容区。

import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { boards } from '../boards'
import { AdminIcon, KoiMark, MoonIcon, SunIcon } from '../components/icons'
import { NotificationBell } from '../components/NotificationBell'
import { UserMenu } from '../components/UserMenu'
import { useAuth } from '../features/auth/useAuth'
import { useSettings } from '../features/settings/useSettings'

export function MainLayout() {
  const { settings, updateSettings } = useSettings()
  const { isAuthenticated, isAdmin } = useAuth()
  const isDark = settings.theme === 'dark'
  const navigate = useNavigate()

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-brand">
          <span className="app-brand-badge" aria-hidden="true">
            <KoiMark />
          </span>
          <span className="app-brand-text">
            <span className="app-brand-name">博学小鲤</span>
            <span className="app-brand-tag">校园生活百事通</span>
          </span>
        </div>

        <nav className="app-nav" aria-label="主导航">
          {boards.map((board) => (
            <NavLink
              key={board.id}
              to={board.path}
              className={({ isActive }) =>
                isActive ? 'app-nav-item app-nav-item--active' : 'app-nav-item'
              }
            >
              <span className="app-nav-icon">{board.icon}</span>
              <span>{board.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="app-header-actions">
          {isAdmin && (
            <button
              className="theme-toggle"
              type="button"
              aria-label="管理员后台"
              title="管理员后台"
              onClick={() => navigate('/admin')}
            >
              <AdminIcon />
            </button>
          )}

          {isAuthenticated ? (
            <>
              <NotificationBell />
              <UserMenu />
            </>
          ) : (
            <button
              className="login-btn"
              type="button"
              onClick={() => navigate('/login')}
            >
              登录
            </button>
          )}

          <button
            className="theme-toggle"
            type="button"
            aria-label={isDark ? '切换到浅色模式' : '切换到深色模式'}
            onClick={() => updateSettings({ theme: isDark ? 'light' : 'dark' })}
          >
            {isDark ? <SunIcon /> : <MoonIcon />}
          </button>
        </div>
      </header>

      <main className="app-content">
        <Outlet />
      </main>
    </div>
  )
}
