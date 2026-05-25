// 管理员后台 — LobeChat 风格侧边栏 + 内容区布局
// Ref: lobehub/lobe-chat 侧边栏导航 + ant-design/pro-components ProTable actionRef 模式

import type { ReactNode } from 'react'
import { useState } from 'react'
import { BookIcon, ClipboardIcon, ServerIcon } from '../components/icons'
import { EntryForm } from '../features/admin/EntryForm'
import { EntryTable } from '../features/admin/EntryTable'
import { ReviewQueue } from '../features/admin/ReviewQueue'
import { useAdminEntries } from '../features/admin/useAdminEntries'
import { useAuth } from '../features/auth/useAuth'
import { useToast } from '../components/toast'

type Tab = 'entries' | 'review' | 'crawler'

interface SidebarItem {
  key: Tab
  label: string
  icon: ReactNode
  count?: number
}

export function AdminPage() {
  const [tab, setTab] = useState<Tab>('entries')
  const { username } = useAuth()
  const { toast } = useToast()

  const allEntries = useAdminEntries({ pageSize: 10 })
  const reviewEntries = useAdminEntries({ pageSize: 10, status: 'pending' })

  const sidebar: SidebarItem[] = [
    { key: 'entries', label: '知识条目', icon: <BookIcon /> },
    { key: 'review', label: '审核队列', icon: <ClipboardIcon />, count: reviewEntries.total },
    { key: 'crawler', label: '爬虫管理', icon: <ServerIcon /> },
  ]

  return (
    <div className="admin-layout">
      <aside className="admin-sidebar">
        <div className="admin-sidebar-header">
          <span className="admin-sidebar-title">管理后台</span>
        </div>
        <nav className="admin-sidebar-nav">
          {sidebar.map((item) => (
            <button
              key={item.key}
              className={`admin-sidebar-item ${tab === item.key ? 'admin-sidebar-item--active' : ''}`}
              onClick={() => {
                setTab(item.key)
                if (item.key === 'review') reviewEntries.reload()
              }}
            >
              <span className="admin-sidebar-icon">{item.icon}</span>
              <span>{item.label}</span>
              {item.count !== undefined && item.count > 0 && (
                <span className="admin-sidebar-count">{item.count}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="admin-sidebar-footer">
          <span className="admin-sidebar-user">{username}</span>
        </div>
      </aside>

      {/* 右侧内容区 */}
      <main className="admin-main">
        {tab === 'entries' && (
          <>
            <div className="admin-main-header">
              <h3>知识条目</h3>
            </div>

            <details className="admin-details">
              <summary className="admin-details-summary">+ 新增条目</summary>
              <EntryForm
                onSubmit={async (data) => {
                  const keywords = data.keywords
                    .split(/[,，]/)
                    .map((s) => s.trim())
                    .filter(Boolean)
                  await allEntries.add(data.question, data.answer, keywords)
                  toast('success', '条目已添加')
                }}
                onCancel={() => {}}
                loading={allEntries.loading}
              />
            </details>

            <EntryTable
              entries={allEntries.entries}
              total={allEntries.total}
              page={allEntries.page}
              pageSize={10}
              loading={allEntries.loading}
              error={allEntries.error}
              search={allEntries.search}
              onSearch={allEntries.onSearch}
              onPageChange={allEntries.setPage}
              onEdit={async (id, question, answer, keywords) => {
                await allEntries.edit(id, { question, answer, keywords })
                toast('success', '条目已更新')
              }}
              onDelete={async (id) => {
                await allEntries.remove(id)
                toast('success', '条目已删除')
              }}
            />
          </>
        )}

        {tab === 'review' && (
          <>
            <div className="admin-main-header">
              <h3>审核队列</h3>
              <span className="admin-total">{reviewEntries.total} 条待审</span>
            </div>

            <ReviewQueue
              entries={reviewEntries.entries}
              total={reviewEntries.total}
              page={reviewEntries.page}
              pageSize={10}
              loading={reviewEntries.loading}
              error={reviewEntries.error}
              onPageChange={reviewEntries.setPage}
              onApprove={async (id) => {
                await reviewEntries.approve(id)
                toast('success', '已批准')
              }}
              onReject={async (id, reason) => {
                await reviewEntries.reject(id, reason)
                toast('info', '已驳回')
              }}
            />
          </>
        )}

        {tab === 'crawler' && (
          <>
            <div className="admin-main-header">
              <h3>爬虫管理</h3>
            </div>
            <div className="admin-placeholder">
              <h4>数据采集与更新</h4>
              <p>爬虫增量更新、站点管理与采集日志功能即将上线</p>
            </div>
          </>
        )}
      </main>
    </div>
  )
}
