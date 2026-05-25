// 条目列表表格：查看、编辑、删除

import { useState } from 'react'
import type { EntryFormData, KnowledgeEntry } from './types'
import { EntryForm } from './EntryForm'

interface EntryTableProps {
  entries: KnowledgeEntry[]
  total: number
  page: number
  pageSize: number
  loading: boolean
  error: string
  onPageChange: (page: number) => void
  onEdit: (id: string, data: Partial<EntryFormData>) => Promise<unknown>
  onDelete: (id: string) => Promise<void>
}

export function EntryTable({
  entries,
  total,
  page,
  pageSize,
  loading,
  error,
  onPageChange,
  onEdit,
  onDelete,
}: EntryTableProps) {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [editLoading, setEditLoading] = useState(false)
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="admin-table-wrapper">
      {error && <div className="admin-error">{error}</div>}

      <table className="admin-table">
        <thead>
          <tr>
            <th style={{ width: '30%' }}>问题</th>
            <th style={{ width: '35%' }}>回答</th>
            <th style={{ width: '10%' }}>来源</th>
            <th style={{ width: '10%' }}>状态</th>
            <th style={{ width: '15%' }}>操作</th>
          </tr>
        </thead>
        <tbody>
          {loading && entries.length === 0 ? (
            <tr><td colSpan={5} className="admin-empty">加载中…</td></tr>
          ) : entries.length === 0 ? (
            <tr><td colSpan={5} className="admin-empty">暂无条目</td></tr>
          ) : (
            entries.map((entry) =>
              editingId === entry.id ? (
                <tr key={entry.id}>
                  <td colSpan={5}>
                    <EntryForm
                      initial={{
                        question: entry.question,
                        answer: entry.answer,
                        keywords: entry.keywords.join(', '),
                      }}
                      loading={editLoading}
                      onSubmit={async (data) => {
                        setEditLoading(true)
                        await onEdit(entry.id, data)
                        setEditLoading(false)
                        setEditingId(null)
                      }}
                      onCancel={() => setEditingId(null)}
                    />
                  </td>
                </tr>
              ) : (
                <tr key={entry.id}>
                  <td className="admin-cell-title">{entry.question}</td>
                  <td className="admin-cell-preview">{truncate(entry.answer, 80)}</td>
                  <td>
                    <span className={`admin-badge admin-badge-${entry.source === 'admin' ? 'admin' : 'user'}`}>
                      {entry.source === 'admin' ? '管理员' : '用户投稿'}
                    </span>
                  </td>
                  <td>
                    <span className={`admin-badge admin-badge-${entry.status}`}>
                      {{ approved: '已通过', pending: '待审核', rejected: '已驳回' }[entry.status]}
                    </span>
                  </td>
                  <td className="admin-actions">
                    <button
                      className="admin-btn admin-btn-sm"
                      onClick={() => setEditingId(entry.id)}
                    >
                      编辑
                    </button>
                    <button
                      className="admin-btn admin-btn-sm admin-btn-danger"
                      disabled={deletingId === entry.id}
                      onClick={async () => {
                        if (!confirm('确定删除此条目？')) return
                        setDeletingId(entry.id)
                        await onDelete(entry.id)
                        setDeletingId(null)
                      }}
                    >
                      删除
                    </button>
                  </td>
                </tr>
              )
            )
          )}
        </tbody>
      </table>

      {totalPages > 1 && (
        <div className="admin-pagination">
          <button disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
            上一页
          </button>
          <span>{page} / {totalPages}（共 {total} 条）</span>
          <button disabled={page >= totalPages} onClick={() => onPageChange(page + 1)}>
            下一页
          </button>
        </div>
      )}
    </div>
  )
}

function truncate(text: string, max: number) {
  return text.length > max ? text.slice(0, max) + '…' : text
}
