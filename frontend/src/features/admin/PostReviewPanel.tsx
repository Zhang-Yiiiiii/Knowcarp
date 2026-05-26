// 帖子审核面板：手动触发一轮 LLM 审核 + 展示审核记录（含被判无价值的）
// 状态列按 entry_status 显示真实状态（reject 后能正确翻成「已驳回」）。
// 行可展开看 LLM 采纳/忽略的具体评论 id（点 id 可滚动到帖子原评论，留作 task）。

import { useState } from 'react'
import type { PostReviewLog } from './types'

interface PostReviewPanelProps {
  logs: PostReviewLog[]
  total: number
  page: number
  pageSize: number
  loading: boolean
  running: boolean
  error: string
  onRun: () => void
  onPageChange: (page: number) => void
}

export function PostReviewPanel({
  logs,
  total,
  page,
  pageSize,
  loading,
  running,
  error,
  onRun,
  onPageChange,
}: PostReviewPanelProps) {
  const [expanded, setExpanded] = useState<string | null>(null)
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="admin-table-wrapper">
      <div className="post-review-toolbar">
        <p className="post-review-hint">
          LLM 扫描有<strong>未审过评论</strong>的帖子（已审评论不重复送，省 token），把
          「有确切答案、值得沉淀」的问答整理成草稿写入<strong>审核队列</strong>等你批准；
          批准后即进入知识库检索。下面是每轮判定轨迹，展开可看采纳/忽略了哪些评论。
        </p>
        <button
          className="admin-btn admin-btn-success"
          disabled={running}
          onClick={onRun}
        >
          {running ? '审核中…' : '立即运行一轮审核'}
        </button>
      </div>

      {error && <div className="admin-error">{error}</div>}

      <table className="admin-table">
        <thead>
          <tr>
            <th style={{ width: '15%' }}>审核时间</th>
            <th style={{ width: '10%' }}>判定</th>
            <th style={{ width: '33%' }}>理由</th>
            <th style={{ width: '32%' }}>整理出的问答草稿</th>
            <th style={{ width: '10%' }}>状态</th>
          </tr>
        </thead>
        <tbody>
          {loading && logs.length === 0 ? (
            <tr><td colSpan={5} className="admin-empty">加载中…</td></tr>
          ) : logs.length === 0 ? (
            <tr><td colSpan={5} className="admin-empty">还没有审核记录，点上方按钮运行一轮</td></tr>
          ) : (
            logs.flatMap((log) => {
              const isOpen = expanded === log.id
              const rowClass = isOpen ? 'post-review-row post-review-row--open' : 'post-review-row'
              const rows = [
                <tr
                  key={log.id}
                  className={rowClass}
                  onClick={() => setExpanded(isOpen ? null : log.id)}
                >
                  <td className="admin-cell-preview">{formatTime(log.reviewed_at)}</td>
                  <td>
                    <span
                      className={`post-review-badge ${
                        log.verdict === 'valuable' ? 'post-review-badge--ok' : 'post-review-badge--no'
                      }`}
                    >
                      {log.verdict === 'valuable' ? '有价值' : '无价值'}
                    </span>
                  </td>
                  <td className="admin-cell-preview">{log.reason || '—'}</td>
                  <td className="admin-cell-preview">
                    {log.draft_title ? (
                      <>
                        <div className="admin-cell-title">{log.draft_title}</div>
                        <div className="post-review-draft">{truncate(log.draft_content ?? '', 80)}</div>
                      </>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="admin-cell-preview">{statusLabel(log)}</td>
                </tr>,
              ]
              if (isOpen) {
                rows.push(
                  <tr key={`${log.id}-detail`} className="post-review-detail-row">
                    <td colSpan={5}>
                      <div className="post-review-detail">
                        <div className="post-review-detail-line">
                          <strong>帖子：</strong>
                          <code>{log.post_id}</code>
                          <span className="post-review-detail-muted">
                            本轮审了 {log.reviewed_comment_ids.length} 条评论
                          </span>
                        </div>
                        <CommentIdList label="✓ 采纳" tone="ok" ids={log.supporting_comment_ids} />
                        <CommentIdList label="✗ 忽略" tone="no" ids={log.ignored_comment_ids} />
                      </div>
                    </td>
                  </tr>,
                )
              }
              return rows
            })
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

function statusLabel(log: PostReviewLog): string {
  // 真实状态优先用 entry_status（reject 后能正确反映）；entry 缺失时回落到旧逻辑
  if (log.ingested || log.entry_status === 'approved') return '已入库'
  if (log.entry_status === 'rejected') return '已驳回'
  if (log.entry_status === 'pending') return '待审批'
  return log.verdict === 'valuable' ? '待审批' : '—'
}

function CommentIdList({
  label,
  tone,
  ids,
}: {
  label: string
  tone: 'ok' | 'no'
  ids: string[]
}) {
  if (ids.length === 0) {
    return (
      <div className="post-review-detail-line">
        <span className={`post-review-detail-label post-review-detail-label--${tone}`}>{label}：</span>
        <span className="post-review-detail-muted">（无）</span>
      </div>
    )
  }
  return (
    <div className="post-review-detail-line">
      <span className={`post-review-detail-label post-review-detail-label--${tone}`}>{label}：</span>
      {ids.map((id) => (
        <code key={id} className="post-review-comment-id">{id}</code>
      ))}
    </div>
  )
}

function truncate(text: string, max: number) {
  return text.length > max ? text.slice(0, max) + '…' : text
}

function formatTime(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
