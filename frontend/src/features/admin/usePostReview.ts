// 帖子 LLM 审核 hook：手动触发一轮审核 + 拉取审核记录

import { useCallback, useEffect, useState } from 'react'
import type { PostReviewLog, PostReviewRunResult } from './types'
import { fetchPostReviewLogs, runPostReview } from '../../api/adminApi'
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
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')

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

  const reload = useCallback(async () => {
    const controller = new AbortController()
    await load(controller.signal)
  }, [load])

  const run = useCallback(async (): Promise<PostReviewRunResult> => {
    setRunning(true)
    setError('')
    try {
      const result = await runPostReview(settings.apiBaseUrl)
      await reload()
      return result
    } finally {
      setRunning(false)
    }
  }, [settings.apiBaseUrl, reload])

  return { logs, total, page, setPage, loading, running, error, reload, run }
}
