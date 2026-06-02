// 管理员条目管理 hook — ProTable 风格的 request/response 协议
// Ref: ant-design/pro-components ProTable actionRef.reload() 模式

import { useCallback, useEffect, useRef, useState } from 'react'
import type { KnowledgeEntry } from './types'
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
  status?: string
}

export function useAdminEntries(options: UseAdminEntriesOptions = {}) {
  const { pageSize = 10, status = '' } = options
  const { settings } = useSettings()

  const [entries, setEntries] = useState<KnowledgeEntry[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  // ProTable 风格的 request 函数
  const request = useCallback(async (params?: { page?: number; search?: string }) => {
    setLoading(true)
    setError('')
    const p = params?.page ?? page
    const q = params?.search ?? search
    // Always update page state to stay in sync with caller
    if (params?.page !== undefined && params.page !== page) {
      setPage(params.page)
    }
    try {
      const res = await fetchEntries(settings.apiBaseUrl, {
        status: status || undefined,
        page: p,
        page_size: pageSize,
      })
      let items = res.items
      if (q) {
        const lower = q.toLowerCase()
        items = items.filter(
          (e) =>
            e.question.toLowerCase().includes(lower) ||
            e.answer.toLowerCase().includes(lower) ||
            e.keywords.some((k) => k.toLowerCase().includes(lower)),
        )
      }
      setEntries(items)
      setTotal(items.length > 0 && q ? items.length : res.total)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '加载失败')
    } finally {
      setLoading(false)
    }
  }, [settings.apiBaseUrl, status, page, pageSize, search])

  // ProTable 风格：依赖变化时自动请求
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    void request({ page, search })
  }, [page, status])
  /* eslint-enable react-hooks/set-state-in-effect */

  // 搜索防抖
  const onSearch = useCallback((value: string) => {
    setSearch(value)
    if (searchTimer.current) clearTimeout(searchTimer.current)
    searchTimer.current = setTimeout(() => {
      setPage(1)
      void request({ page: 1, search: value })
    }, 300)
  }, [request])

  // actionRef.reload() 等价物
  const reload = useCallback(() => {
    void request({ page, search })
  }, [request, page, search])

  const add = useCallback(async (question: string, answer: string, keywords: string[], source = 'admin') => {
    await createEntry(settings.apiBaseUrl, { question, answer, keywords, source })
    void request({ page: 1, search })
    setPage(1)
  }, [settings.apiBaseUrl, request, search])

  const edit = useCallback(async (id: string, data: { question?: string; answer?: string; keywords?: string[] }) => {
    await updateEntry(settings.apiBaseUrl, id, data)
    await request()
  }, [settings.apiBaseUrl, request])

  const remove = useCallback(async (id: string) => {
    await deleteEntry(settings.apiBaseUrl, id)
    await request()
  }, [settings.apiBaseUrl, request])

  const approve = useCallback(
    async (id: string, featuredCommentIds: string[] = []) => {
      await approveEntry(settings.apiBaseUrl, id, featuredCommentIds)
      await request()
    },
    [settings.apiBaseUrl, request],
  )

  const reject = useCallback(async (id: string, reason?: string) => {
    await rejectEntry(settings.apiBaseUrl, id, reason)
    await request()
  }, [settings.apiBaseUrl, request])

  return {
    entries,
    total,
    page,
    setPage,
    loading,
    error,
    search,
    onSearch,
    reload,
    add,
    edit,
    remove,
    approve,
    reject,
  }
}
