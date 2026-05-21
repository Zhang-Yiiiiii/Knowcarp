// 主界面骨架：顶部导航栏（含板块切换）+ 下方内容区。

import { NavLink, Outlet } from 'react-router-dom'
import { boards } from '../boards'
import { useSettings } from '../features/settings/useSettings'

export function MainLayout() {
  // 在布局层调用一次，确保主题在整个应用范围内生效。
  useSettings()

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-brand">
          <span className="app-brand-logo" aria-hidden="true">
            🐟
          </span>
          <span className="app-brand-name">博学小鲤</span>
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
              <span className="app-nav-icon" aria-hidden="true">
                {board.icon}
              </span>
              <span>{board.label}</span>
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="app-content">
        <Outlet />
      </main>
    </div>
  )
}
