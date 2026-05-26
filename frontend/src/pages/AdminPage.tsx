// 管理员后台 — LobeChat 风格侧边栏 + 内容区布局
// Ref: lobehub/lobe-chat 侧边栏导航 + ant-design/pro-components ProTable actionRef 模式

import type { ReactNode } from 'react'
import { useState } from 'react'
import { BookIcon, ClipboardIcon, ServerIcon, SparkleIcon, UsersIcon } from '../components/icons'
import { EntryForm } from '../features/admin/EntryForm'
import { EntryTable } from '../features/admin/EntryTable'
import { PostReviewPanel } from '../features/admin/PostReviewPanel'
import { ReviewQueue } from '../features/admin/ReviewQueue'
import { UserManagement } from '../features/admin/UserManagement'
import { useAdminEntries } from '../features/admin/useAdminEntries'
import { useAdminUsers } from '../features/admin/useAdminUsers'
import { usePostReview } from '../features/admin/usePostReview'
import { useAuth } from '../features/auth/useAuth'
import { useToast } from '../components/toast'

type Tab = 'entries' | 'review' | 'post-review' | 'users' | 'crawler'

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
  const adminUsers = useAdminUsers()
  const postReview = usePostReview({ pageSize: 50 })

  const sidebar: SidebarItem[] = [
    { key: 'entries', label: '知识条目', icon: <BookIcon /> },
    { key: 'review', label: '审核队列', icon: <ClipboardIcon />, count: reviewEntries.total },
    { key: 'post-review', label: '帖子审核', icon: <SparkleIcon /> },
    { key: 'users', label: '用户管理', icon: <UsersIcon /> },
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
                if (item.key === 'entries') allEntries.reload()
                if (item.key === 'users') adminUsers.reload()
                if (item.key === 'post-review') postReview.reload()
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
        )}

        {tab === 'post-review' && (
          <PostReviewPanel
            logs={postReview.logs}
            total={postReview.total}
            page={postReview.page}
            pageSize={postReview.pageSize}
            loading={postReview.loading}
            error={postReview.error}
            onPageChange={postReview.setPage}
            onApprove={postReview.approve}
            onReject={postReview.reject}
            onRefresh={postReview.reload}
          />
        )}

        {tab === 'users' && (
          <UserManagement
            users={adminUsers.users}
            total={adminUsers.total}
            page={adminUsers.page}
            pageSize={adminUsers.pageSize}
            loading={adminUsers.loading}
            error={adminUsers.error}
            search={adminUsers.search}
            onSearch={adminUsers.onSearch}
            status={adminUsers.status}
            onStatusFilter={adminUsers.onStatusFilter}
            role={adminUsers.role}
            onRoleFilter={adminUsers.onRoleFilter}
            onPageChange={adminUsers.onPageChange}
            onSetRole={adminUsers.setRole}
            onDisable={adminUsers.disable}
          />
        )}

        {tab === 'crawler' && (
          <div className="admin-placeholder">
            <ServerIcon width={48} height={48} strokeWidth={1.2} />
            <h4>数据采集与更新</h4>
            <p>爬虫增量更新、站点管理与采集日志功能即将上线</p>
          </div>
        )}
      </main>
    </div>
  )
}
