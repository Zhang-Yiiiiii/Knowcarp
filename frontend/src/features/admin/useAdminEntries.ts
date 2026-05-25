// 管理员条目管理 hook

import { useCallback, useEffect, useState } from 'react'
import type { EntryFormData, KnowledgeEntry } from './types'
import {
  approveEntry,
  createEntry,
  deleteEntry,
  fetchEntries,
  rejectEntry,
  updateEntry,
} from '../../api/adminApi'
import { ApiError } from '../../api/client'
import { useSettings } from '../settings/useSettings'

interface UseAdminEntriesOptions {
  pageSize?: number
}

export function useAdminEntries(options: UseAdminEntriesOptions = {}) {
  const { pageSize = 20 } = options
  const { settings } = useSettings()

  const [entries, setEntries] = useState<KnowledgeEntry[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await fetchEntries(settings.apiBaseUrl, {
        status: status || undefined,
        page,
        page_size: pageSize,
      })
      setEntries(res.items)
      setTotal(res.total)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '加载失败')
    } finally {
      setLoading(false)
    }
  }, [settings.apiBaseUrl, status, page, pageSize])

  useEffect(() => {
    void load()
  }, [load])

  const add = useCallback(async (data: EntryFormData, source = 'admin') => {
    const entry = await createEntry(settings.apiBaseUrl, {
      question: data.question,
      answer: data.answer,
      keywords: data.keywords
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean),
      source,
    })
    await load()
    return entry
  }, [settings.apiBaseUrl, load])

  const edit = useCallback(async (id: string, data: Partial<EntryFormData>) => {
    const payload: Record<string, unknown> = {}
    if (data.question !== undefined) payload.question = data.question
    if (data.answer !== undefined) payload.answer = data.answer
    if (data.keywords !== undefined) {
      payload.keywords = data.keywords
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean)
    }
    const entry = await updateEntry(settings.apiBaseUrl, id, payload)
    await load()
    return entry
  }, [settings.apiBaseUrl, load])

  const remove = useCallback(async (id: string) => {
    await deleteEntry(settings.apiBaseUrl, id)
    await load()
  }, [settings.apiBaseUrl, load])

  const approve = useCallback(async (id: string) => {
    await approveEntry(settings.apiBaseUrl, id)
    await load()
  }, [settings.apiBaseUrl, load])

  const reject = useCallback(async (id: string, reason?: string) => {
    await rejectEntry(settings.apiBaseUrl, id, reason)
    await load()
  }, [settings.apiBaseUrl, load])

  return {
    entries,
    total,
    page,
    setPage,
    status,
    setStatus,
    loading,
    error,
    load,
    add,
    edit,
    remove,
    approve,
    reject,
  }
}
