// 管理员后台：条目管理 + 审核队列（Tab 切换）

import { useState } from 'react'
import { EntryForm } from '../features/admin/EntryForm'
import { EntryTable } from '../features/admin/EntryTable'
import { ReviewQueue } from '../features/admin/ReviewQueue'
import { useAdminEntries } from '../features/admin/useAdminEntries'
import { useAuth } from '../features/auth/useAuth'

type Tab = 'entries' | 'review'

export function AdminPage() {
  const [tab, setTab] = useState<Tab>('entries')
  const { username } = useAuth()

  const allEntries = useAdminEntries({ pageSize: 10 })
  const reviewEntries = useAdminEntries({ pageSize: 10 })

  const queueCount = reviewEntries.total

  return (
    <div className="admin-page">
      <div className="admin-header">
        <h2>管理员后台</h2>
        <span className="admin-user">当前用户：{username}</span>
      </div>

      <div className="admin-tabs">
        <button
          className={`admin-tab ${tab === 'entries' ? 'admin-tab--active' : ''}`}
          onClick={() => setTab('entries')}
        >
          条目管理
        </button>
        <button
          className={`admin-tab ${tab === 'review' ? 'admin-tab--active' : ''}`}
          onClick={() => {
            setTab('review')
            reviewEntries.load()
          }}
        >
          审核队列
          {queueCount > 0 && (
            <span className="admin-tab-badge">{queueCount}</span>
          )}
        </button>
      </div>

      {tab === 'entries' && (
        <div className="admin-section">
          <details className="admin-details">
            <summary className="admin-details-summary">+ 新增条目</summary>
            <EntryForm
              onSubmit={async (data) => { await allEntries.add(data) }}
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
            onPageChange={allEntries.setPage}
            onEdit={allEntries.edit}
            onDelete={allEntries.remove}
          />
        </div>
      )}

      {tab === 'review' && (
        <div className="admin-section">
          <ReviewQueue
            entries={reviewEntries.entries}
            total={reviewEntries.total}
            page={reviewEntries.page}
            pageSize={10}
            loading={reviewEntries.loading}
            error={reviewEntries.error}
            onPageChange={reviewEntries.setPage}
            onApprove={reviewEntries.approve}
            onReject={reviewEntries.reject}
          />
        </div>
      )}
    </div>
  )
}
