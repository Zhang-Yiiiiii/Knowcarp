// 帖子审核面板：手动触发一轮 LLM 审核 + 展示审核记录（含被判无价值的）
// 状态列按 entry_status 显示真实状态（reject 后能正确翻成「已驳回」）。
// 行可展开看 LLM 采纳/忽略的具体评论 id（点 id 可滚动到帖子原评论，留作 task）。

import { useState } from 'react'
import type { PostReviewLog, PostReviewStatus } from './types'

interface PostReviewPanelProps {
  logs: PostReviewLog[]
  total: number
  page: number
  pageSize: number
  loading: boolean
  running: boolean
  error: string
  status: PostReviewStatus | null
  onRun: () => void
  onPageChange: (page: number) => void
  /** 隐藏顶部「运行 + 状态条」工具栏——日志 tab 只看历史，运行入口在工作区。 */
  showToolbar?: boolean
}

export function PostReviewPanel({
  logs,
  total,
  page,
  pageSize,
  loading,
  running,
  error,
  status,
  onRun,
  onPageChange,
  showToolbar = true,
}: PostReviewPanelProps) {
  const [expanded, setExpanded] = useState<string | null>(null)
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const llmMissing = status !== null && !status.llm_configured
  const runDisabled = running || llmMissing

  return (
    <div className="admin-table-wrapper">
      {showToolbar && (
      <div className="post-review-toolbar">
        <p className="post-review-hint">
          这里是历史审核轨迹（含被判无价值的）。待你拍板的有价值候选请去
          <strong>审核工作区</strong>逐条处理。
        </p>
        <button
          className="admin-btn admin-btn-success"
          disabled={runDisabled}
          title={llmMissing ? '后端未配置 LLM_API_KEY，无法审核' : undefined}
          onClick={onRun}
        >
          {running ? '审核中…' : '立即运行一轮审核'}
        </button>
      </div>
      )}

      {showToolbar && <StatusBanner status={status} />}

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

function StatusBanner({ status }: { status: PostReviewStatus | null }) {
  if (status === null) return null

  if (!status.llm_configured) {
    return (
      <div className="post-review-status post-review-status--warn">
        ⚠️ 后端 <code>LLM_API_KEY</code> 未配置——后台定时审核任务无法启动，手动运行也会失败。
      </div>
    )
  }

  const intervalLabel = formatInterval(status.interval_seconds)
  const last = status.last_run_at
    ? `上次：${formatTime(status.last_run_at)}`
    : '尚未跑过'
  const summary = status.last_summary
    ? `扫 ${status.last_summary.scanned} 帖 · 审 ${status.last_summary.reviewed} · 新候选 ${status.last_summary.valuable}`
    : null

  return (
    <div className="post-review-status">
      <span className="post-review-status-dot post-review-status-dot--ok" />
      <span>定时审核：每 {intervalLabel} 一轮</span>
      <span className="post-review-status-sep">·</span>
      <span>{last}</span>
      {summary && (
        <>
          <span className="post-review-status-sep">·</span>
          <span>{summary}</span>
        </>
      )}
      {status.running && (
        <>
          <span className="post-review-status-sep">·</span>
          <span className="post-review-status-running">运行中</span>
        </>
      )}
      {status.last_error && (
        <>
          <span className="post-review-status-sep">·</span>
          <span className="post-review-status-error" title={status.last_error}>
            上次失败：{truncate(status.last_error, 40)}
          </span>
        </>
      )}
    </div>
  )
}

function formatInterval(seconds: number): string {
  if (!seconds || seconds <= 0) return '？'
  const hours = seconds / 3600
  if (hours >= 1 && Number.isInteger(hours)) return `${hours} 小时`
  if (hours >= 1) return `${hours.toFixed(1)} 小时`
  const minutes = seconds / 60
  if (minutes >= 1 && Number.isInteger(minutes)) return `${minutes} 分钟`
  return `${seconds} 秒`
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
