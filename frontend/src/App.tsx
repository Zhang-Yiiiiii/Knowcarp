// 应用路由：主布局 + 板块页面（由 boards 注册表数据驱动），未匹配路径回退到聊天。
// 登录页独立于 MainLayout（无顶栏）；管理员页由 AuthGuard 保护。

import { Navigate, Route, Routes } from 'react-router-dom'
import { MainLayout } from './layout/MainLayout'
import { boards } from './boards'
import { LoginPage } from './pages/LoginPage'
import { AuthGuard } from './features/auth/AuthGuard'

// 管理员页面懒加载（Phase 3-4 实现）
function AdminPagePlaceholder() {
  return (
    <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-2)' }}>
      管理员页面（待 Phase 3-4 实现）
    </div>
  )
}

export function App() {
  return (
    <Routes>
      {/* 登录页：独立路由，不套 MainLayout */}
      <Route path="/login" element={<LoginPage />} />

      {/* 主界面：带顶栏导航 */}
      <Route element={<MainLayout />}>
        <Route index element={<Navigate to="/chat" replace />} />
        {boards.map((board) => (
          <Route key={board.id} path={board.path} element={board.element} />
        ))}
        {/* 管理员页面：需登录且 role=admin */}
        <Route
          path="/admin"
          element={
            <AuthGuard>
              <AdminPagePlaceholder />
            </AuthGuard>
          }
        />
        <Route path="*" element={<Navigate to="/chat" replace />} />
      </Route>
    </Routes>
  )
}
