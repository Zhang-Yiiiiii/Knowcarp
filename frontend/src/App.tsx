// 应用路由：主布局 + 板块页面（由 boards 注册表数据驱动），未匹配路径回退到聊天。
// 登录页独立于 MainLayout（无顶栏）；管理员页由 AuthGuard 保护。

import { Navigate, Route, Routes } from 'react-router-dom'
import { MainLayout } from './layout/MainLayout'
import { boards } from './boards'
import { LoginPage } from './pages/LoginPage'
import { AdminPage } from './pages/AdminPage'
import { AuthGuard } from './features/auth/AuthGuard'
import { ToastProvider } from './components/toast'

export function App() {
  return (
    <ToastProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<MainLayout />}>
          <Route index element={<Navigate to="/chat" replace />} />
          {boards.map((board) => (
            <Route key={board.id} path={board.path} element={board.element} />
          ))}
          <Route
            path="/admin"
            element={
              <AuthGuard>
                <AdminPage />
              </AuthGuard>
            }
          />
          <Route path="*" element={<Navigate to="/chat" replace />} />
        </Route>
      </Routes>
    </ToastProvider>
  )
}
