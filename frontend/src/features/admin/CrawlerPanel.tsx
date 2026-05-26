// 爬虫管理面板：状态、操作、来源表格、日志查看。

import { useState } from 'react'
import { useCrawler } from './useCrawler'
import { ServerIcon, SourceIcon } from '../../components/icons'

function formatTime(iso: string): string {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    return d.toLocaleString('zh-CN', { hour12: false })
  } catch {
    return iso
  }
}

function formatDuration(sec: number): string {
  if (!sec || sec <= 0) return '—'
  if (sec < 60) return `${Math.round(sec)}s`
  const m = Math.floor(sec / 60)
  const s = Math.round(sec % 60)
  return `${m}m ${s}s`
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function CrawlerPanel() {
  const {
    status,
    sources,
    logs,
    logContent,
    logFilename,
    loading,
    error,
    triggering,
    triggerError,
    runCrawl,
    viewLog,
    refresh,
  } = useCrawler()

  const [logLines, setLogLines] = useState(200)

  const handleViewLog = (filename: string) => {
    setLogLines(200)
    viewLog(filename)
  }

  return (
    <div className="crawler-panel">
      {/* -------- 状态卡片 -------- */}
      <div className="settings-card">
        <h2 className="settings-section-title">爬虫状态</h2>

        {loading && !status ? (
          <p className="settings-hint">加载中…</p>
        ) : error ? (
          <p className="settings-hint settings-hint--fail" role="alert">{error}</p>
        ) : status ? (
          <div className="crawler-status-grid">
            <div className="crawler-stat">
              <span className="crawler-stat-label">运行状态</span>
              <span className={`crawler-badge ${status.is_running ? 'crawler-badge--running' : 'crawler-badge--idle'}`}>
                <span className="crawler-dot" />
                {status.is_running ? '运行中' : '空闲'}
              </span>
            </div>

            {status.is_running && status.current_stage && (
              <div className="crawler-stat">
                <span className="crawler-stat-label">当前阶段</span>
                <span className="crawler-stat-value">{status.current_stage}</span>
              </div>
            )}

            <div className="crawler-stat">
              <span className="crawler-stat-label">上次运行</span>
              <span className="crawler-stat-value">{formatTime(status.last_run)}</span>
            </div>

            <div className="crawler-stat">
              <span className="crawler-stat-label">上次耗时</span>
              <span className="crawler-stat-value">{formatDuration(status.last_duration_sec)}</span>
            </div>

            <div className="crawler-stat">
              <span className="crawler-stat-label">上次结果</span>
              <span className={`crawler-badge ${status.last_result === 'success' ? 'crawler-badge--ok' : ''}`}>
                {status.last_result === 'success' ? '成功' : status.last_result === 'failed' ? '失败' : '—'}
              </span>
              {status.last_error && <span className="crawler-error-hint">{status.last_error}</span>}
            </div>

            <div className="crawler-stat">
              <span className="crawler-stat-label">来源数 / 总文章</span>
              <span className="crawler-stat-value">{status.sources_count} / {status.total_articles}</span>
            </div>
          </div>
        ) : null}

        <div className="settings-actions" style={{ marginTop: 16 }}>
          <button
            className="primary-button"
            type="button"
            disabled={status?.is_running || triggering}
            onClick={runCrawl}
          >
            {triggering ? '启动中…' : status?.is_running ? '采集中…' : '开始增量采集'}
          </button>
          <button className="ghost-button" type="button" onClick={refresh} disabled={loading}>
            刷新
          </button>
        </div>

        {triggerError && (
          <p className="settings-hint settings-hint--fail" role="alert" style={{ marginTop: 8 }}>
            {triggerError}
          </p>
        )}
      </div>

      {/* -------- 来源表格 -------- */}
      <div className="settings-card" style={{ marginTop: 20 }}>
        <h2 className="settings-section-title">采集来源 ({sources.length})</h2>
        {sources.length === 0 ? (
          <p className="settings-hint">暂无来源数据，请先执行一次采集。</p>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>来源名称</th>
                  <th>文章数</th>
                  <th>最新文章日期</th>
                  <th>上次采集</th>
                </tr>
              </thead>
              <tbody>
                {sources.map((s) => (
                  <tr key={s.name}>
                    <td className="admin-table-name">{s.name}</td>
                    <td>{s.articles_count}</td>
                    <td>{s.last_article_date || '—'}</td>
                    <td>{formatTime(s.last_crawl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* -------- 日志查看器 -------- */}
      <div className="settings-card" style={{ marginTop: 20 }}>
        <h2 className="settings-section-title">采集日志</h2>
        {logs.length === 0 ? (
          <p className="settings-hint">暂无日志文件。</p>
        ) : (
          <div style={{ display: 'flex', gap: 12 }}>
            <div style={{ minWidth: 260, maxWidth: 300 }}>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>日志文件</th>
                      <th>大小</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((l) => (
                      <tr
                        key={l.filename}
                        className={l.filename === logFilename ? 'admin-table-row--active' : ''}
                        style={{ cursor: 'pointer' }}
                        onClick={() => handleViewLog(l.filename)}
                      >
                        <td className="admin-table-name" style={{ fontSize: 13 }}>{l.filename}</td>
                        <td style={{ fontSize: 13 }}>{formatBytes(l.size_bytes)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {logFilename && (
                <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 8 }}>
                  <label style={{ fontSize: 13 }}>显示行数</label>
                  <select
                    value={logLines}
                    onChange={(e) => {
                      const n = Number(e.target.value)
                      setLogLines(n)
                      viewLog(logFilename)
                    }}
                    style={{ fontSize: 13 }}
                  >
                    <option value={100}>100</option>
                    <option value={200}>200</option>
                    <option value={500}>500</option>
                    <option value={1000}>1000</option>
                  </select>
                </div>
              )}
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              {logContent ? (
                <pre className="crawler-log-viewer">{logContent}</pre>
              ) : logFilename ? (
                <p className="settings-hint">加载中…</p>
              ) : (
                <div className="admin-placeholder" style={{ padding: 40 }}>
                  <SourceIcon width={32} height={32} strokeWidth={1.2} />
                  <p>点击左侧日志文件查看内容</p>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
