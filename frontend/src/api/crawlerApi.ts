// 爬虫管理 API：触发采集、查看状态、日志、来源。

import { apiFetch } from './client'
import { getToken } from '../features/auth/authStore'

function authHeaders(): Record<string, string> {
  const token = getToken()
  if (!token) return {}
  return { Authorization: `Bearer ${token}` }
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

export async function triggerCrawl(baseUrl: string): Promise<{ status: string }> {
  return apiFetch<{ status: string }>(baseUrl, '/admin/crawler/run', {
    method: 'POST',
    headers: authHeaders(),
  })
}

export async function stopCrawl(baseUrl: string): Promise<{ status: string }> {
  return apiFetch<{ status: string }>(baseUrl, '/admin/crawler/stop', {
    method: 'POST',
    headers: authHeaders(),
  })
}

export async function fetchCrawlerStatus(baseUrl: string): Promise<CrawlerStatusResponse> {
  return apiFetch<CrawlerStatusResponse>(baseUrl, '/admin/crawler/status', {
    headers: authHeaders(),
  })
}

export async function fetchCrawlerSources(baseUrl: string): Promise<CrawlerSource[]> {
  return apiFetch<CrawlerSource[]>(baseUrl, '/admin/crawler/sources', {
    headers: authHeaders(),
  })
}

export async function fetchCrawlerLogs(baseUrl: string): Promise<CrawlerLogEntry[]> {
  return apiFetch<CrawlerLogEntry[]>(baseUrl, '/admin/crawler/logs', {
    headers: authHeaders(),
  })
}

export async function fetchCrawlerLogContent(
  baseUrl: string,
  filename: string,
  lines: number = 200,
): Promise<CrawlerLogContent> {
  return apiFetch<CrawlerLogContent>(
    baseUrl,
    `/admin/crawler/logs/${encodeURIComponent(filename)}?lines=${lines}`,
    { headers: authHeaders() },
  )
}
