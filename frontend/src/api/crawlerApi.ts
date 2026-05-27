// 爬虫管理 API：触发采集、查看状态、日志、来源。

import { ApiError, apiFetch } from './client'
import { getToken } from '../features/auth/authStore'

function authHeaders(): Record<string, string> {
  const token = getToken()
  if (!token) return {}
  return { Authorization: `Bearer ${token}` }
}

/** 包装 API 调用，401 时给出明确的重新登录指引 */
async function withAuth<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn()
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      throw new ApiError(401, '认证已过期，请前往 /admin/login 重新登录')
    }
    throw err
  }
}

export interface CrawlerStatusResponse {
  is_running: boolean
  last_run: string
  last_result: string
  last_error: string
  last_duration_sec: number
  current_stage: string
  manifest_updated_at: string
  sources_count: number
  total_articles: number
}

export interface CrawlerSource {
  name: string
  last_crawl: string
  articles_count: number
  last_article_date: string
  newest_id_seen: string
}

export interface CrawlerLogEntry {
  filename: string
  size_bytes: number
  modified: string
}

export interface CrawlerLogContent {
  filename: string
  lines: number
  content: string
}

export function triggerCrawl(baseUrl: string): Promise<{ status: string }> {
  return withAuth(() =>
    apiFetch<{ status: string }>(baseUrl, '/admin/crawler/run', {
      method: 'POST',
      headers: authHeaders(),
    }),
  )
}

export function stopCrawl(baseUrl: string): Promise<{ status: string }> {
  return withAuth(() =>
    apiFetch<{ status: string }>(baseUrl, '/admin/crawler/stop', {
      method: 'POST',
      headers: authHeaders(),
    }),
  )
}

export function fetchCrawlerStatus(baseUrl: string): Promise<CrawlerStatusResponse> {
  return withAuth(() =>
    apiFetch<CrawlerStatusResponse>(baseUrl, '/admin/crawler/status', {
      headers: authHeaders(),
    }),
  )
}

export function fetchCrawlerSources(baseUrl: string): Promise<CrawlerSource[]> {
  return withAuth(() =>
    apiFetch<CrawlerSource[]>(baseUrl, '/admin/crawler/sources', {
      headers: authHeaders(),
    }),
  )
}

export function fetchCrawlerLogs(baseUrl: string): Promise<CrawlerLogEntry[]> {
  return withAuth(() =>
    apiFetch<CrawlerLogEntry[]>(baseUrl, '/admin/crawler/logs', {
      headers: authHeaders(),
    }),
  )
}

export function clearCrawlerLogs(baseUrl: string): Promise<{ deleted: number }> {
  return withAuth(() =>
    apiFetch<{ deleted: number }>(baseUrl, '/admin/crawler/logs', {
      method: 'DELETE',
      headers: authHeaders(),
    }),
  )
}

export function fetchCrawlerLogContent(
  baseUrl: string,
  filename: string,
  lines: number = 200,
): Promise<CrawlerLogContent> {
  return withAuth(() =>
    apiFetch<CrawlerLogContent>(
      baseUrl,
      `/admin/crawler/logs/${encodeURIComponent(filename)}?lines=${lines}`,
      { headers: authHeaders() },
    ),
  )
}

export function triggerSourceCrawl(
  baseUrl: string,
  sourceName: string,
  reset: boolean = false,
): Promise<{ status: string }> {
  return withAuth(() =>
    apiFetch<{ status: string }>(
      baseUrl,
      `/admin/crawler/sources/${encodeURIComponent(sourceName)}/run?reset=${reset}`,
      { method: 'POST', headers: authHeaders() },
    ),
  )
}

export function resetSource(
  baseUrl: string,
  sourceName: string,
): Promise<{ ok: boolean }> {
  return withAuth(() =>
    apiFetch<{ ok: boolean }>(
      baseUrl,
      `/admin/crawler/sources/${encodeURIComponent(sourceName)}`,
      { method: 'DELETE', headers: authHeaders() },
    ),
  )
}

export interface CrawlerHistoryRecord {
  run_at: string
  result: string
  duration_sec: number
  error: string
  total_articles: number
  sources_count: number
}

export function fetchCrawlerHistory(
  baseUrl: string,
  limit: number = 20,
): Promise<CrawlerHistoryRecord[]> {
  return withAuth(() =>
    apiFetch<CrawlerHistoryRecord[]>(
      baseUrl,
      `/admin/crawler/history?limit=${limit}`,
      { headers: authHeaders() },
    ),
  )
}

export interface CrawlerSchedule {
  enabled: boolean
  interval_hours: number
  last_run: string | null
  next_run: string | null
}

export function fetchCrawlerSchedule(baseUrl: string): Promise<CrawlerSchedule> {
  return withAuth(() =>
    apiFetch<CrawlerSchedule>(baseUrl, '/admin/crawler/schedule', {
      headers: authHeaders(),
    }),
  )
}

export function updateCrawlerSchedule(
  baseUrl: string,
  body: { enabled?: boolean; interval_hours?: number },
): Promise<CrawlerSchedule> {
  return withAuth(() =>
    apiFetch<CrawlerSchedule>(baseUrl, '/admin/crawler/schedule', {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify(body),
    }),
  )
}

export function downloadCrawlerLog(baseUrl: string, filename: string): Promise<void> {
  return withAuth(async () => {
    const url = `${baseUrl.replace(/\/+$/, '')}/admin/crawler/logs/${encodeURIComponent(filename)}?download=true`
    const resp = await fetch(url, { headers: authHeaders() })
    if (!resp.ok) throw new ApiError(resp.status, '下载失败')
    const blob = await resp.blob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = filename
    a.click()
    URL.revokeObjectURL(a.href)
  })
}
