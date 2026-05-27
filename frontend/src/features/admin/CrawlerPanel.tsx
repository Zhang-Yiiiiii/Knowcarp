// 爬虫管理面板：状态概览、操作、来源表格、日志查看。

import { useEffect, useRef, useState } from 'react'
import { useCrawler } from './useCrawler'
import { ServerIcon, SourceIcon, SparkleIcon } from '../../components/icons'

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------

function formatTime(iso: string): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('zh-CN', { hour12: false })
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

// ---------------------------------------------------------------------------
// skeleton
// ---------------------------------------------------------------------------

function SkeletonBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="cp-skeleton">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="cp-skeleton-bar"
          style={{ width: `${92 - i * 14}%` }}
        />
      ))}
    </div>
  )
}

// ---------------------------------------------------------------------------
// metric card
// ---------------------------------------------------------------------------

function MetricCard({
  label,
  value,
  tone,
}: {
  label: string
  value: string | number
  tone?: 'ok' | 'fail' | 'run' | 'neutral'
}) {
  const toneClass = tone ? `cp-metric--${tone}` : 'cp-metric--neutral'
  return (
    <div className={`cp-metric ${toneClass}`}>
      <span className="cp-metric-value">{value}</span>
      <span className="cp-metric-label">{label}</span>
    </div>
  )
}

// ---------------------------------------------------------------------------
// panel sections
// ---------------------------------------------------------------------------

function StatusCard({
  status,
  loading,
  error,
  triggering,
  stopping,
  triggerError,
  runCrawl,
  requestStop,
  refresh,
}: {
  status: ReturnType<typeof useCrawler>['status']
  loading: boolean
  error: string | null
  triggering: boolean
  stopping: boolean
  triggerError: string | null
  runCrawl: () => void
  requestStop: () => void
  refresh: () => void
}) {
  const running = status?.is_running ?? false
  const stopped = status?.last_result === 'stopped'
  const busy = running || triggering

  let pillLabel: string
  let pillClass: string
  if (running) {
    pillLabel = '运行中'
    pillClass = 'cp-pill--run'
  } else if (stopped) {
    pillLabel = '已停止'
    pillClass = 'cp-pill--stop'
  } else {
    pillLabel = '空闲'
    pillClass = 'cp-pill--idle'
  }

  return (
    <div className="cp-card">
      <div className="cp-card-top">
        <div>
          <h3 className="cp-card-title">爬虫状态</h3>
          <div className="cp-status-row">
            <span className={`cp-pill ${pillClass}`}>
              <span className="cp-pill-dot" />
              {pillLabel}
            </span>
            {running && status.current_stage && (
              <span className="cp-stage-hint">{status.current_stage}</span>
            )}
          </div>
        </div>

        {running && (
          <div className="cp-progress-wrap" role="progressbar" aria-label="爬虫运行中">
            <div className="cp-progress-track" />
          </div>
        )}
      </div>

      {loading && !status ? (
        <SkeletonBlock rows={3} />
      ) : error ? (
        <div className="cp-err-banner" role="alert">
          <span>{error}</span>
          <button className="cp-btn-text" type="button" onClick={refresh}>
            重试
          </button>
        </div>
      ) : status ? (
        <>
          <div className="cp-metrics">
            <MetricCard
              label="上次运行"
              value={formatTime(status.last_run)}
              tone={
                status.last_result === 'success' ? 'ok'
                : status.last_result === 'failed' ? 'fail'
                : status.last_result === 'stopped' ? 'fail'
                : 'neutral'
              }
            />
            <MetricCard label="上次耗时" value={formatDuration(status.last_duration_sec)} />
            <MetricCard label="来源数" value={status.sources_count} />
            <MetricCard label="文章总数" value={status.total_articles} />
          </div>
          {(status.last_result === 'failed' || status.last_result === 'stopped') && status.last_error && (
            <div className="cp-err-banner" role="alert">
              <span>{status.last_result === 'stopped' ? '已停止: ' : '采集失败: '}{status.last_error}</span>
            </div>
          )}
          {!status.last_run && !running && (
            <p className="cp-empty-desc" style={{ marginTop: 12, textAlign: 'left' }}>
              首次使用？点击下方「开始增量采集」启动爬虫，自动收集校园网站数据。
            </p>
          )}
        </>
      ) : null}

      <div className="cp-card-actions">
        {running ? (
          <button
            className="cp-btn-danger"
            type="button"
            disabled={stopping}
            onClick={requestStop}
          >
            {stopping ? (
              <>
                <span className="cp-spin" />
                停止中…
              </>
            ) : (
              '停止采集'
            )}
          </button>
        ) : (
          <button className="cp-btn-primary" type="button" disabled={triggering} onClick={runCrawl}>
            {triggering ? (
              <>
                <span className="cp-spin" />
                启动中…
              </>
            ) : (
              <>
                <SparkleIcon width={15} height={15} />
                开始增量采集
              </>
            )}
          </button>
        )}
        <button className="cp-btn-ghost" type="button" onClick={refresh} disabled={loading}>
          刷新
        </button>
      </div>

      {triggerError && (
        <p className="cp-err-note" role="alert">
          {triggerError}
        </p>
      )}
    </div>
  )
}

function SourcesTable({
  sources,
  running,
  onRunSource,
  onResetSource,
}: {
  sources: ReturnType<typeof useCrawler>['sources']
  running: boolean
  onRunSource: (name: string) => void
  onResetSource: (name: string) => void
}) {
  const [actionSource, setActionSource] = useState<string | null>(null)
  const prevRunning = useRef(running)
  useEffect(() => {
    if (prevRunning.current && !running) setActionSource(null)
    prevRunning.current = running
  }, [running])
  const [search, setSearch] = useState('')
  const [sortBy, setSortBy] = useState<'name' | 'articles' | 'last_crawl'>('name')

  let filtered = sources
  if (search.trim()) {
    const q = search.trim().toLowerCase()
    filtered = sources.filter((s) => s.name.toLowerCase().includes(q))
  }
  const sorted = [...filtered].sort((a, b) => {
    if (sortBy === 'articles') return b.articles_count - a.articles_count
    if (sortBy === 'last_crawl') return b.last_crawl.localeCompare(a.last_crawl)
    return a.name.localeCompare(b.name)
  })

  if (sources.length === 0) {
    return (
      <div className="cp-card">
        <h3 className="cp-card-title">采集来源</h3>
        <div className="cp-empty">
          <ServerIcon width={36} height={36} strokeWidth={1.2} />
          <p className="cp-empty-title">暂无来源数据</p>
          <p className="cp-empty-desc">执行首次爬取后将显示各站点采集状态</p>
        </div>
      </div>
    )
  }

  return (
    <div className="cp-card">
      <div className="cp-card-top">
        <h3 className="cp-card-title" style={{ marginBottom: 0 }}>
          采集来源
          <span className="cp-chip">{sources.length}</span>
        </h3>
        <div className="cp-log-actions">
          <input
            className="cp-search-input"
            type="text"
            placeholder="搜索来源…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="cp-sort-select"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
          >
            <option value="name">按名称</option>
            <option value="articles">按文章数</option>
            <option value="last_crawl">按最近采集</option>
          </select>
        </div>
      </div>
      <div className="cp-table-wrap">
        <table className="cp-table">
          <thead>
            <tr>
              <th>来源名称</th>
              <th className="cp-num-col">文章数</th>
              <th>最新文章</th>
              <th>上次采集</th>
              <th className="cp-num-col" style={{ width: 100 }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((s) => (
              <tr key={s.name}>
                <td>
                  <div className="cp-source-name">
                    <span className={`cp-source-mark${s.articles_count > 0 ? ' cp-source-mark--active' : ''}`} />
                    {s.name}
                  </div>
                </td>
                <td className="cp-num-col cp-bold">{s.articles_count}</td>
                <td className="cp-muted-col">{s.last_article_date || '—'}</td>
                <td className="cp-muted-col">{formatTime(s.last_crawl)}</td>
                <td className="cp-num-col">
                  <div className="cp-source-actions">
                    <button
                      className="cp-btn-mini"
                      disabled={running || actionSource === s.name}
                      title="增量采集此来源"
                      onClick={() => {
                        setActionSource(s.name)
                        onRunSource(s.name)
                      }}
                    >
                      {actionSource === s.name ? (
                        <span className="cp-spin" style={{ width: 12, height: 12 }} />
                      ) : (
                        <SparkleIcon width={13} height={13} />
                      )}
                    </button>
                    <button
                      className="cp-btn-mini cp-btn-mini--reset"
                      disabled={running || s.articles_count === 0}
                      title="重置采集记录（下次将全量抓取）"
                      onClick={() => {
                        if (confirm(`确定重置「${s.name}」的采集记录？下次重爬将从第一页重新全量抓取。`)) {
                          onResetSource(s.name)
                        }
                      }}
                    >
                      ↺
                    </button>
                  </div>
                </td>
              </tr>
            ))}
            {sorted.length === 0 && search.trim() && (
              <tr>
                <td colSpan={5} style={{ textAlign: 'center', padding: 20, color: 'var(--text-3)' }}>
                  无匹配来源
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function LogViewer({
  logs,
  logContent,
  logFilename,
  viewLog,
  clearLogs,
  downloadLog,
}: {
  logs: ReturnType<typeof useCrawler>['logs']
  logContent: string
  logFilename: string
  viewLog: (filename: string) => void
  clearLogs: () => void
  downloadLog: (filename: string) => void
}) {
  const [confirmClear, setConfirmClear] = useState(false)
  const [logLines, setLogLines] = useState(200)
  const [logSearch, setLogSearch] = useState('')

  const handleSelect = (filename: string) => {
    setLogLines(200)
    setLogSearch('')
    viewLog(filename)
  }

  const renderContent = () => {
    if (!logContent) return null
    if (!logSearch.trim()) {
      return <pre className="cp-log-content">{logContent}</pre>
    }
    const q = logSearch.trim().toLowerCase()
    const lines = logContent.split('\n')
    const result = lines
      .map((line, i) => (line.toLowerCase().includes(q) ? line : null))
      .filter((l): l is string => l !== null)
    if (result.length === 0) {
      return (
        <pre className="cp-log-content" style={{ color: 'var(--text-3)', fontStyle: 'italic' }}>
          未找到匹配 "{logSearch}" 的行
        </pre>
      )
    }
    return (
      <pre className="cp-log-content">
        {result.map((line, i) => (
          <span key={i}>
            {line.split(new RegExp(`(${logSearch.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi')).map((part, j) =>
              part.toLowerCase() === q.toLowerCase()
                ? <mark key={j} className="cp-log-highlight">{part}</mark>
                : part
            )}
            {'\n'}
          </span>
        ))}
      </pre>
    )
  }

  if (logs.length === 0) {
    return (
      <div className="cp-card">
        <h3 className="cp-card-title">采集日志</h3>
        <div className="cp-empty">
          <SourceIcon width={36} height={36} strokeWidth={1.2} />
          <p className="cp-empty-title">暂无日志</p>
          <p className="cp-empty-desc">执行一次采集后将在此查看详细运行日志</p>
        </div>
      </div>
    )
  }

  return (
    <div className="cp-card">
      <div className="cp-card-top">
        <h3 className="cp-card-title" style={{ marginBottom: 0 }}>
          采集日志
          <span className="cp-chip">{logs.length}</span>
        </h3>
        <div className="cp-log-actions">
          {logFilename && (
            <button className="cp-btn-ghost" type="button" onClick={() => downloadLog(logFilename)}>
              下载
            </button>
          )}
          {confirmClear ? (
            <>
              <span className="cp-stage-hint">确认删除全部日志？</span>
              <button className="cp-btn-danger" type="button" onClick={() => { clearLogs(); setConfirmClear(false) }}>
                确认清除
              </button>
              <button className="cp-btn-ghost" type="button" onClick={() => setConfirmClear(false)}>
                取消
              </button>
            </>
          ) : (
            <button className="cp-btn-ghost" type="button" onClick={() => setConfirmClear(true)}>
              清除日志
            </button>
          )}
        </div>
      </div>

      <div className="cp-log-grid">
        {/* --- 左侧日志列表 --- */}
        <div className="cp-log-list">
          <div className="cp-table-wrap cp-log-table-wrap">
            <table className="cp-table">
              <thead>
                <tr>
                  <th>日志文件</th>
                  <th className="cp-num-col">大小</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr
                    key={l.filename}
                    data-active={l.filename === logFilename}
                    onClick={() => handleSelect(l.filename)}
                    className="cp-click-row"
                  >
                    <td className="cp-log-fn">{l.filename}</td>
                    <td className="cp-num-col">{formatBytes(l.size_bytes)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {logFilename && (
            <>
              <div className="cp-log-lines">
                <label>行数</label>
                <select
                  value={logLines}
                  onChange={(e) => {
                    const n = Number(e.target.value)
                    setLogLines(n)
                    viewLog(logFilename)
                  }}
                >
                  <option value={100}>100</option>
                  <option value={200}>200</option>
                  <option value={500}>500</option>
                  <option value={1000}>1000</option>
                </select>
              </div>
              <div className="cp-log-lines">
                <input
                  className="cp-search-input"
                  type="text"
                  placeholder="搜索日志…"
                  value={logSearch}
                  onChange={(e) => setLogSearch(e.target.value)}
                  style={{ width: '100%' }}
                />
              </div>
            </>
          )}
        </div>

        {/* --- 右侧日志内容 --- */}
        <div className="cp-log-body">
          {logContent ? (
            renderContent()
          ) : logFilename ? (
            <SkeletonBlock rows={8} />
          ) : (
            <div className="cp-empty" style={{ padding: 40 }}>
              <SourceIcon width={32} height={32} strokeWidth={1.2} />
              <p className="cp-empty-desc">点击左侧文件查看内容</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function HistoryTable({
  history,
}: {
  history: ReturnType<typeof useCrawler>['history']
}) {
  if (history.length === 0) {
    return (
      <div className="cp-card">
        <h3 className="cp-card-title">运行历史</h3>
        <div className="cp-empty">
          <ServerIcon width={36} height={36} strokeWidth={1.2} />
          <p className="cp-empty-title">暂无历史记录</p>
          <p className="cp-empty-desc">执行采集后将自动记录每次运行的结果</p>
        </div>
      </div>
    )
  }

  return (
    <div className="cp-card">
      <div className="cp-card-top">
        <h3 className="cp-card-title" style={{ marginBottom: 0 }}>
          运行历史
          <span className="cp-chip">{history.length}</span>
        </h3>
      </div>
      <div className="cp-table-wrap">
        <table className="cp-table">
          <thead>
            <tr>
              <th>时间</th>
              <th>结果</th>
              <th className="cp-num-col">耗时</th>
              <th className="cp-num-col">文章</th>
            </tr>
          </thead>
          <tbody>
            {history.map((h, i) => (
              <tr key={i}>
                <td className="cp-muted-col">{formatTime(h.run_at)}</td>
                <td>
                  <span className={`cp-pill${h.result === 'success' ? ' cp-pill--run' : h.result === 'stopped' ? ' cp-pill--stop' : ' cp-pill--idle'}`}
                    style={{ fontSize: 11 }}>
                    <span className="cp-pill-dot" />
                    {h.result === 'success' ? '成功' : h.result === 'stopped' ? '已停止' : '失败'}
                  </span>
                </td>
                <td className="cp-num-col">{formatDuration(h.duration_sec)}</td>
                <td className="cp-num-col cp-bold">{h.total_articles}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ScheduleCard({
  schedule,
  updating,
  onUpdateSchedule,
}: {
  schedule: ReturnType<typeof useCrawler>['schedule']
  updating: boolean
  onUpdateSchedule: (patch: { enabled?: boolean; interval_hours?: number }) => void
}) {
  if (!schedule) return null

  const intervals = [
    { h: 1, label: '1 小时' },
    { h: 3, label: '3 小时' },
    { h: 6, label: '6 小时' },
    { h: 12, label: '12 小时' },
    { h: 24, label: '24 小时' },
    { h: 48, label: '48 小时' },
    { h: 168, label: '7 天' },
  ]

  return (
    <div className="cp-card">
      <div className="cp-card-top">
        <h3 className="cp-card-title" style={{ marginBottom: 0 }}>
          定时采集
          <span className={`cp-pill ${schedule.enabled ? 'cp-pill--run' : 'cp-pill--idle'}`}
            style={{ fontSize: 11 }}>
            <span className="cp-pill-dot" />
            {schedule.enabled ? '已启用' : '已禁用'}
          </span>
        </h3>
      </div>

      <div className="cp-schedule-body">
        <div className="cp-schedule-row">
          <label>
            <input
              type="checkbox"
              checked={schedule.enabled}
              disabled={updating}
              onChange={(e) => onUpdateSchedule({ enabled: e.target.checked })}
            />
            <span>启用定时采集</span>
          </label>
        </div>

        <div className="cp-schedule-row">
          <label style={{ fontSize: 12, color: 'var(--text-3)' }}>采集间隔</label>
          <select
            className="cp-sort-select"
            value={schedule.interval_hours}
            disabled={!schedule.enabled || updating}
            onChange={(e) => onUpdateSchedule({ interval_hours: parseInt(e.target.value) })}
          >
            {intervals.map((iv) => (
              <option key={iv.h} value={iv.h}>{iv.label}</option>
            ))}
          </select>
        </div>

        {schedule.enabled && schedule.next_run && (
          <p className="cp-empty-desc" style={{ margin: '8px 0 0', textAlign: 'left' }}>
            下次采集时间：{formatTime(schedule.next_run)}
          </p>
        )}
        {schedule.last_run && (
          <p className="cp-empty-desc" style={{ margin: '2px 0 0', textAlign: 'left' }}>
            上次定时执行：{formatTime(schedule.last_run)}
          </p>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------

export function CrawlerPanel() {
  const crawler = useCrawler()

  return (
    <div className="cp-root">
      <StatusCard
        status={crawler.status}
        loading={crawler.loading}
        error={crawler.error}
        triggering={crawler.triggering}
        stopping={crawler.stopping}
        triggerError={crawler.triggerError}
        runCrawl={crawler.runCrawl}
        requestStop={crawler.requestStop}
        refresh={crawler.refresh}
      />
      <SourcesTable
        sources={crawler.sources}
        running={crawler.status?.is_running ?? false}
        onRunSource={(name) => crawler.runSourceCrawl(name, false)}
        onResetSource={crawler.resetSourceManifest}
      />
      <ScheduleCard
        schedule={crawler.schedule}
        updating={crawler.scheduleUpdating}
        onUpdateSchedule={crawler.updateSchedule}
      />
      <HistoryTable history={crawler.history} />
      <LogViewer
        logs={crawler.logs}
        logContent={crawler.logContent}
        logFilename={crawler.logFilename}
        viewLog={crawler.viewLog}
        clearLogs={crawler.clearLogs}
        downloadLog={crawler.downloadLog}
      />
    </div>
  )
}
