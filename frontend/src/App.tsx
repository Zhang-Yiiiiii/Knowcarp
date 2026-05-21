// 应用路由：主布局 + 板块页面（由 boards 注册表数据驱动），未匹配路径回退到聊天。

import { Navigate, Route, Routes } from 'react-router-dom'
import { MainLayout } from './layout/MainLayout'
import { boards } from './boards'

export function App() {
  return (
    <Routes>
      <Route element={<MainLayout />}>
        <Route index element={<Navigate to="/chat" replace />} />
        {boards.map((board) => (
          <Route key={board.id} path={board.path} element={board.element} />
        ))}
        <Route path="*" element={<Navigate to="/chat" replace />} />
      </Route>
    </Routes>
  )
}
