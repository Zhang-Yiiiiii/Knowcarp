// 应用路由：主布局 + 板块页面（由 boards 注册表数据驱动）。
// 登录/注册页独立于 MainLayout（无顶栏）；管理员页由 AuthGuard 保护。

import { Navigate, Route, Routes } from 'react-router-dom'
import { MainLayout } from './layout/MainLayout'
import { boards } from './boards'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { ProfilePage } from './pages/ProfilePage'
import { AdminProfilePage } from './pages/AdminProfilePage'
import { AdminPage } from './pages/AdminPage'
import { NotificationPage } from './pages/NotificationPage'
import { NotificationSettingsPage } from './pages/NotificationSettingsPage'
import { AuthGuard } from './features/auth/AuthGuard'
import { ToastProvider } from './components/toast'

export function App() {
  return (
    <ToastProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/admin/login" element={<LoginPage adminRedirect />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route element={<MainLayout />}>
          <Route index element={<Navigate to="/chat" replace />} />
          {boards.map((board) => (
            <Route key={board.id} path={board.path} element={board.element} />
          ))}
          <Route
            path="/profile"
            element={
              <AuthGuard>
                <ProfilePage />
              </AuthGuard>
            }
          />
          <Route
            path="/admin/profile"
            element={
              <AuthGuard requireAdmin>
                <AdminProfilePage />
              </AuthGuard>
            }
          />
          <Route
            path="/admin"
            element={
              <AuthGuard requireAdmin>
                <AdminPage />
              </AuthGuard>
            }
          />
          <Route path="/notification" element={<NotificationPage />} />
          <Route path="/settings/notification" element={<NotificationSettingsPage />} />
          <Route path="/settings/account" element={<NotificationSettingsPage />} />
          <Route path="*" element={<Navigate to="/chat" replace />} />
        </Route>
      </Routes>
    </ToastProvider>
  )
}
