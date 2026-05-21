// 主界面骨架：顶部导航栏（品牌 + 板块切换 + 主题切换）+ 下方内容区。

import { NavLink, Outlet } from 'react-router-dom'
import { boards } from '../boards'
import { KoiMark, MoonIcon, SunIcon } from '../components/icons'
import { useSettings } from '../features/settings/useSettings'

export function MainLayout() {
  const { settings, updateSettings } = useSettings()
  const isDark = settings.theme === 'dark'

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

        <button
          className="theme-toggle"
          type="button"
          aria-label={isDark ? '切换到浅色模式' : '切换到深色模式'}
          onClick={() => updateSettings({ theme: isDark ? 'light' : 'dark' })}
        >
          {isDark ? <SunIcon /> : <MoonIcon />}
        </button>
      </header>

      <main className="app-content">
        <Outlet />
      </main>
    </div>
  )
}
