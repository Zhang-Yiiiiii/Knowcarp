// 管理员用户管理 hook — ProTable 风格
// Ref: ant-design/pro-components ProTable actionRef.reload() 模式

import { useCallback, useEffect, useRef, useState } from 'react'
import type { UserItem } from '../../api/adminApi'
import { disableUserApi, fetchUsers, updateUserApi } from '../../api/adminApi'
import { ApiError } from '../../api/client'
import { useSettings } from '../settings/useSettings'

export function useAdminUsers() {
  const { settings } = useSettings()
  const [users, setUsers] = useState<UserItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [role, setRoleFilter] = useState('')
  const pageSize = 10

  const load = useCallback(
    async (p?: number, s?: string, st?: string, r?: string) => {
      const currentPage = p ?? page
      const currentSearch = s !== undefined ? s : search
      const currentStatus = st !== undefined ? st : status
      const currentRole = r !== undefined ? r : role
      setLoading(true)
      setError('')
      try {
        const res = await fetchUsers(settings.apiBaseUrl, {
          page: currentPage,
          page_size: pageSize,
          search: currentSearch || undefined,
          status: currentStatus || undefined,
          role: currentRole || undefined,
        })
        setUsers(res.items)
        setTotal(res.total)
        setPage(currentPage)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : '加载失败')
      } finally {
        setLoading(false)
      }
    },
    [settings.apiBaseUrl, page, search, status, role],
  )

  // eslint-disable-next-line react-hooks/set-state-in-effect, react-hooks/exhaustive-deps
  useEffect(() => { void load() }, [])

  const reload = useCallback(() => load(), [load])

  const onSearch = useCallback(
    (value: string) => {
      setSearch(value)
      if (searchTimer.current) clearTimeout(searchTimer.current)
      searchTimer.current = setTimeout(() => {
        load(1, value, status, role)
      }, 300)
    },
    [load, status, role],
  )

  const onStatusFilter = useCallback(
    (value: string) => {
      setStatus(value)
      load(1, search, value, role)
    },
    [load, search, role],
  )

  const onRoleFilter = useCallback(
    (value: string) => {
      setRoleFilter(value)
      load(1, search, status, value)
    },
    [load, search, status],
  )

  const setRole = useCallback(
    async (userId: number, role: string) => {
      await updateUserApi(settings.apiBaseUrl, userId, { role })
      reload()
    },
    [settings.apiBaseUrl, reload],
  )

  const disable = useCallback(
    async (userId: number) => {
      await disableUserApi(settings.apiBaseUrl, userId)
      reload()
    },
    [settings.apiBaseUrl, reload],
  )

  return {
    users, total, page, pageSize, loading, error,
    search, onSearch, status, onStatusFilter, role, onRoleFilter,
    onPageChange: (p: number) => load(p),
    setRole, disable, reload,
  } as const
}
