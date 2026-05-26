// 帖子审核面板：手动触发一轮 LLM 审核 + 展示审核记录（含被判无价值的）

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
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="admin-table-wrapper">
      <div className="post-review-toolbar">
        <p className="post-review-hint">
          LLM 扫描有评论的帖子，把「有确切答案、值得沉淀」的问答整理成草稿，写入
          <strong>审核队列</strong>等你批准；批准后即进入知识库检索。下面是每次审核的判定轨迹。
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
            logs.map((log) => (
              <tr key={log.id}>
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
                <td className="admin-cell-preview">
                  {log.ingested ? '已入库' : log.verdict === 'valuable' ? '待审批' : '—'}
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

function formatTime(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
