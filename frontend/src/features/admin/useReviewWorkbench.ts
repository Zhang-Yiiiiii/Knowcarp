// 审核工作区 hook：拉所有待审候选（带完整上下文），逐条精审 + 批准 / 驳回 / 改草稿。

import { useCallback, useEffect, useState } from 'react'
import type { ReviewCandidate } from './types'
import {
  approveEntry,
  fetchReviewCandidates,
  rejectEntry,
  updateEntry,
} from '../../api/adminApi'
import { ApiError } from '../../api/client'
import { useSettings } from '../settings/useSettings'

export function useReviewWorkbench() {
  const { settings } = useSettings()
  const [candidates, setCandidates] = useState<ReviewCandidate[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [actionId, setActionId] = useState<string | null>(null)

  const load = useCallback(
    (signal: AbortSignal) =>
      fetchReviewCandidates(settings.apiBaseUrl)
        .then((res) => {
          if (signal.aborted) return
          setCandidates(res.items)
          setError('')
        })
        .catch((e) => {
          if (signal.aborted) return
          setError(e instanceof ApiError ? e.message : '加载失败')
        })
        .finally(() => {
          if (!signal.aborted) setLoading(false)
        }),
    [settings.apiBaseUrl],
  )

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [load])

  const reload = useCallback(async () => {
    setLoading(true)
    const controller = new AbortController()
    await load(controller.signal)
  }, [load])

  // 批准前若草稿被改过，先 PUT 落库再 approve（质量把关）。
  const approve = useCallback(
    async (
      entryId: string,
      opts: { featuredCommentIds?: string[]; question?: string; answer?: string } = {},
    ) => {
      setActionId(entryId)
      try {
        if (opts.question !== undefined || opts.answer !== undefined) {
          await updateEntry(settings.apiBaseUrl, entryId, {
            question: opts.question,
            answer: opts.answer,
          })
        }
        await approveEntry(settings.apiBaseUrl, entryId, opts.featuredCommentIds ?? [])
        setCandidates((prev) => prev.filter((c) => c.entry_id !== entryId))
      } finally {
        setActionId(null)
      }
    },
    [settings.apiBaseUrl],
  )

  const reject = useCallback(
    async (entryId: string, reason?: string) => {
      setActionId(entryId)
      try {
        await rejectEntry(settings.apiBaseUrl, entryId, reason)
        setCandidates((prev) => prev.filter((c) => c.entry_id !== entryId))
      } finally {
        setActionId(null)
      }
    },
    [settings.apiBaseUrl],
  )

  return { candidates, loading, error, actionId, reload, approve, reject }
}
