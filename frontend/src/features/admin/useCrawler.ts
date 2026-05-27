// 爬虫管理 Hook：状态轮询 + 来源/日志拉取 + 触发/停止采集。

import { useCallback, useEffect, useRef, useState } from 'react'
import { useSettings } from '../settings/useSettings'
import {
  type CrawlerStatusResponse,
  type CrawlerSource,
  type CrawlerLogEntry,
  type CrawlerHistoryRecord,
  type CrawlerSchedule,
  triggerCrawl,
  stopCrawl,
  triggerSourceCrawl,
  resetSource,
  clearCrawlerLogs,
  downloadCrawlerLog,
  fetchCrawlerStatus,
  fetchCrawlerSources,
  fetchCrawlerLogs,
  fetchCrawlerLogContent,
  fetchCrawlerHistory,
  fetchCrawlerSchedule,
  updateCrawlerSchedule,
} from '../../api/crawlerApi'
import { ApiError } from '../../api/client'

const POLL_INTERVAL_MS = 3000

export interface CrawlerState {
  status: CrawlerStatusResponse | null
  sources: CrawlerSource[]
  logs: CrawlerLogEntry[]
  history: CrawlerHistoryRecord[]
  schedule: CrawlerSchedule | null
  scheduleUpdating: boolean
  logContent: string
  logFilename: string
  loading: boolean
  error: string | null
  triggering: boolean
  stopping: boolean
  triggerError: string | null
}

export function useCrawler() {
  const { settings } = useSettings()
  const baseUrl = settings.apiBaseUrl
  const [state, setState] = useState<CrawlerState>({
    status: null,
    sources: [],
    logs: [],
    history: [],
    schedule: null,
    scheduleUpdating: false,
    logContent: '',
    logFilename: '',
    loading: true,
    error: null,
    triggering: false,
    stopping: false,
    triggerError: null,
  })

  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const mounted = useRef(true)

  // Load initial data
  const load = useCallback(async () => {
    try {
      const [status, sources, logs, history, schedule] = await Promise.all([
        fetchCrawlerStatus(baseUrl),
        fetchCrawlerSources(baseUrl),
        fetchCrawlerLogs(baseUrl),
        fetchCrawlerHistory(baseUrl),
        fetchCrawlerSchedule(baseUrl),
      ])
      if (!mounted.current) return
      setState((prev) => ({ ...prev, status, sources, logs, history, schedule, loading: false, error: null }))
      return status
    } catch (err) {
      if (!mounted.current) return null
      const msg = err instanceof ApiError ? err.message : '加载失败'
      setState((prev) => ({ ...prev, loading: false, error: msg }))
      return null
    }
  }, [baseUrl])

  // Poll status while crawl is running
  const startPolling = useCallback(() => {
    const poll = async () => {
      try {
        const status = await fetchCrawlerStatus(baseUrl)
        if (!mounted.current) return
        setState((prev) => ({ ...prev, status, stopping: false }))
        if (status.is_running) {
          pollTimer.current = setTimeout(poll, POLL_INTERVAL_MS)
        } else {
          const [sources, logs, history] = await Promise.all([
            fetchCrawlerSources(baseUrl),
            fetchCrawlerLogs(baseUrl),
            fetchCrawlerHistory(baseUrl),
          ])
          if (mounted.current) {
            setState((prev) => ({ ...prev, sources, logs, history }))
          }
        }
      } catch {
        if (mounted.current) {
          pollTimer.current = setTimeout(poll, POLL_INTERVAL_MS)
        }
      }
    }
    poll()
  }, [baseUrl])

  // Initial load
  useEffect(() => {
    mounted.current = true
    load().then((status) => {
      if (status?.is_running) startPolling()
    })
    return () => {
      mounted.current = false
      if (pollTimer.current) clearTimeout(pollTimer.current)
    }
  }, [load, startPolling])

  // Trigger crawl
  const runCrawl = useCallback(async () => {
    setState((prev) => ({ ...prev, triggering: true, triggerError: null }))
    try {
      await triggerCrawl(baseUrl)
      setState((prev) => ({ ...prev, triggering: false }))
      startPolling()
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '启动失败'
      setState((prev) => ({ ...prev, triggering: false, triggerError: msg }))
    }
  }, [baseUrl, startPolling])

  // Stop crawl
  const requestStop = useCallback(async () => {
    setState((prev) => ({ ...prev, stopping: true, triggerError: null }))
    try {
      await stopCrawl(baseUrl)
      // Polling will pick up the stopped state
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '停止失败'
      setState((prev) => ({ ...prev, stopping: false, triggerError: msg }))
    }
  }, [baseUrl])

  // View log
  const viewLog = useCallback(
    async (filename: string) => {
      setState((prev) => ({ ...prev, logFilename: filename, logContent: '' }))
      try {
        const result = await fetchCrawlerLogContent(baseUrl, filename)
        if (mounted.current) {
          setState((prev) => ({ ...prev, logContent: result.content }))
        }
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : '加载日志失败'
        setState((prev) => ({ ...prev, logContent: `[错误] ${msg}` }))
      }
    },
    [baseUrl],
  )

  // Clear logs
  const clearLogs = useCallback(async () => {
    try {
      const result = await clearCrawlerLogs(baseUrl)
      if (result.deleted > 0) {
        setState((prev) => ({ ...prev, logs: [], logContent: '', logFilename: '' }))
      }
    } catch {
      // silently fail
    }
  }, [baseUrl])

  // Run single source
  const runSourceCrawl = useCallback(async (sourceName: string, reset: boolean = false) => {
    try {
      const result = await triggerSourceCrawl(baseUrl, sourceName, reset)
      if (result.status === 'started') {
        startPolling()
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '启动失败'
      setState((prev) => ({ ...prev, triggerError: msg }))
    }
  }, [baseUrl, startPolling])

  // Reset source manifest
  const resetSourceManifest = useCallback(async (sourceName: string) => {
    try {
      await resetSource(baseUrl, sourceName)
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '重置失败'
      setState((prev) => ({ ...prev, triggerError: msg }))
    }
  }, [baseUrl])

  // Load history
  const loadHistory = useCallback(async () => {
    try {
      const records = await fetchCrawlerHistory(baseUrl)
      if (mounted.current) {
        setState((prev) => ({ ...prev, history: records }))
      }
    } catch { /* silent */ }
  }, [baseUrl])

  // Update schedule
  const updateSchedule = useCallback(async (patch: { enabled?: boolean; interval_hours?: number }) => {
    setState((prev) => ({ ...prev, scheduleUpdating: true }))
    try {
      const schedule = await updateCrawlerSchedule(baseUrl, patch)
      if (mounted.current) {
        setState((prev) => ({ ...prev, schedule, scheduleUpdating: false }))
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '更新失败'
      setState((prev) => ({ ...prev, scheduleUpdating: false, triggerError: msg }))
    }
  }, [baseUrl])

  // Download log
  const downloadLog = useCallback(async (filename: string) => {
    try {
      await downloadCrawlerLog(baseUrl, filename)
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : '下载失败'
      setState((prev) => ({ ...prev, triggerError: msg }))
    }
  }, [baseUrl])

  const refresh = useCallback(() => {
    setState((prev) => ({ ...prev, loading: true, error: null }))
    load().then((status) => {
      if (status?.is_running) startPolling()
    })
  }, [load, startPolling])

  return { ...state, runCrawl, requestStop, viewLog, clearLogs, runSourceCrawl, resetSourceManifest, loadHistory, updateSchedule, downloadLog, refresh }
}
