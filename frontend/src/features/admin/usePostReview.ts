// 帖子 LLM 审核 hook：手动触发一轮审核 + 拉取审核记录 + 拉取运行时状态

import { useCallback, useEffect, useState } from 'react'
import type { PostReviewLog, PostReviewRunResult, PostReviewStatus } from './types'
import {
  fetchPostReviewLogs,
  fetchPostReviewStatus,
  runPostReview,
} from '../../api/adminApi'
import { ApiError } from '../../api/client'
import { useSettings } from '../settings/useSettings'

interface UsePostReviewOptions {
  pageSize?: number
}

export function usePostReview(options: UsePostReviewOptions = {}) {
  const { pageSize = 10 } = options
  const { settings } = useSettings()

  const [logs, setLogs] = useState<PostReviewLog[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPageRaw] = useState(1)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState<PostReviewStatus | null>(null)

  // setState 全部放在 promise 回调（异步边界之后）里，避免在 effect 同步路径直接 setState
  const load = useCallback(
    (signal: AbortSignal) =>
      fetchPostReviewLogs(settings.apiBaseUrl, page, pageSize)
        .then((res) => {
          if (signal.aborted) return
          setLogs(res.items)
          setTotal(res.total)
          setError('')
        })
        .catch((e) => {
          if (signal.aborted) return
          setError(e instanceof ApiError ? e.message : '加载失败')
        })
        .finally(() => {
          if (!signal.aborted) setLoading(false)
        }),
    [settings.apiBaseUrl, page, pageSize],
  )

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [load])

  // 翻页前 setLoading(true)，让加载反馈在 page 变化时也能展示。
  // 不放在 effect body 内，避免触发 react-hooks/set-state-in-effect。
  const setPage = useCallback((next: number) => {
    setLoading(true)
    setPageRaw(next)
  }, [])

  const reload = useCallback(async () => {
    setLoading(true)
    const controller = new AbortController()
    await load(controller.signal)
  }, [load])

  // 状态独立拉，与 logs 并行（不阻塞）；运行后也要刷新一次
  const loadStatus = useCallback(
    (signal: AbortSignal) =>
      fetchPostReviewStatus(settings.apiBaseUrl)
        .then((s) => {
          if (signal.aborted) return
          setStatus(s)
        })
        .catch(() => {
          // status 拉不到不影响面板主体，silently swallow
        }),
    [settings.apiBaseUrl],
  )

  useEffect(() => {
    const controller = new AbortController()
    void loadStatus(controller.signal)
    return () => controller.abort()
  }, [loadStatus])

  const run = useCallback(async (): Promise<PostReviewRunResult> => {
    setRunning(true)
    setError('')
    try {
      const result = await runPostReview(settings.apiBaseUrl)
      await reload()
      const controller = new AbortController()
      await loadStatus(controller.signal)
      return result
    } finally {
      setRunning(false)
    }
  }, [settings.apiBaseUrl, reload, loadStatus])

  return { logs, total, page, setPage, loading, running, error, status, reload, run }
}
