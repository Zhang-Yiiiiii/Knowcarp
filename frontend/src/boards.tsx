// 主界面板块注册表：导航与路由的单一数据源。
// 新增板块只需在 boards 数组追加一项，顶部导航与路由都会自动适配。

import type { ReactNode } from 'react'
import { ChatPage } from './pages/ChatPage'
import { PostsPage } from './pages/PostsPage'
import { SettingsPage } from './pages/SettingsPage'

export interface Board {
  id: string
  label: string
  path: string
  icon: string
  element: ReactNode
}

export const boards: Board[] = [
  { id: 'chat', label: '聊天', path: '/chat', icon: '💬', element: <ChatPage /> },
  { id: 'posts', label: '帖子', path: '/posts', icon: '📋', element: <PostsPage /> },
  {
    id: 'settings',
    label: '设置',
    path: '/settings',
    icon: '⚙️',
    element: <SettingsPage />,
  },
]
