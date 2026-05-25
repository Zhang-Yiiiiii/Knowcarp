// 审核队列：待审核条目的批准 / 驳回

import { useState } from 'react'
import type { KnowledgeEntry } from './types'

interface ReviewQueueProps {
  entries: KnowledgeEntry[]
  total: number
  page: number
  pageSize: number
  loading: boolean
  error: string
  onPageChange: (page: number) => void
  onApprove: (id: string) => Promise<void>
  onReject: (id: string, reason?: string) => Promise<void>
}

export function ReviewQueue({
  entries,
  total,
  page,
  pageSize,
  loading,
  error,
  onPageChange,
  onApprove,
  onReject,
}: ReviewQueueProps) {
  const [actionId, setActionId] = useState<string | null>(null)
  const [rejectId, setRejectId] = useState<string | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="admin-table-wrapper">
      {error && <div className="admin-error">{error}</div>}

      <table className="admin-table">
        <thead>
          <tr>
            <th style={{ width: '28%' }}>问题</th>
            <th style={{ width: '32%' }}>回答</th>
            <th style={{ width: '12%' }}>关键词</th>
            <th style={{ width: '28%' }}>操作</th>
          </tr>
        </thead>
        <tbody>
          {loading && entries.length === 0 ? (
            <tr><td colSpan={4} className="admin-empty">加载中…</td></tr>
          ) : entries.length === 0 ? (
            <tr><td colSpan={4} className="admin-empty">审核队列为空</td></tr>
          ) : (
            entries.map((entry) => (
              <tr key={entry.id}>
                <td className="admin-cell-title">{entry.question}</td>
                <td className="admin-cell-preview">{truncate(entry.answer, 100)}</td>
                <td className="admin-cell-preview">{entry.keywords.join(', ') || '—'}</td>
                <td className="admin-actions">
                  {rejectId === entry.id ? (
                    <>
                      <input
                        type="text"
                        className="admin-reject-input"
                        placeholder="驳回原因（可选）"
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        autoFocus
                      />
                      <button
                        className="admin-btn admin-btn-sm admin-btn-danger"
                        disabled={!!actionId}
                        onClick={async () => {
                          setActionId(entry.id)
                          await onReject(entry.id, rejectReason || undefined)
                          setActionId(null)
                          setRejectId(null)
                          setRejectReason('')
                        }}
                      >
                        确认驳回
                      </button>
                      <button
                        className="admin-btn admin-btn-sm"
                        onClick={() => { setRejectId(null); setRejectReason('') }}
                      >
                        取消
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        className="admin-btn admin-btn-sm admin-btn-success"
                        disabled={actionId === entry.id}
                        onClick={async () => {
                          setActionId(entry.id)
                          await onApprove(entry.id)
                          setActionId(null)
                        }}
                      >
                        批准
                      </button>
                      <button
                        className="admin-btn admin-btn-sm admin-btn-danger"
                        onClick={() => setRejectId(entry.id)}
                      >
                        驳回
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))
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
