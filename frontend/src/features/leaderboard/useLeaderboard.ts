// 排行榜状态 Hook：维护当前时间窗、加载/错误状态、最近一次响应。

import { useCallback, useEffect, useRef, useState } from 'react'
import {
  fetchLeaderboard,
  type LeaderboardResponse,
  type LeaderboardWindow,
} from '../../api/leaderboard'
import { ApiError } from '../../api/client'

export interface UseLeaderboardOptions {
  apiBaseUrl: string
  /** 初始时间窗，默认 daily。 */
  initialWindow?: LeaderboardWindow
  /** 拉取条目数，默认 10。 */
  limit?: number
}

export interface UseLeaderboardResult {
  /** 当前选中的时间窗。 */
  window: LeaderboardWindow
  /** 最近一次成功的响应；初始为 null。 */
  data: LeaderboardResponse | null
  /** 是否正在请求。 */
  isLoading: boolean
  /** 上一次失败的错误信息；成功后会被清空。 */
  error: string | null
  /** 切换时间窗（自动触发重新拉取）。 */
  setWindow: (window: LeaderboardWindow) => void
  /** 主动重新拉取当前窗的数据。 */
  refresh: () => Promise<void>
}

/**
 * 拉取排行榜。
 *
 * - apiBaseUrl 或 window 变化时自动重拉；
 * - 慢响应到达时若发现窗口已切换，丢弃旧响应避免覆盖；
 * - 网络错误不会清空已有数据，便于在错误状态下继续显示上一次结果。
 */
export function useLeaderboard({
  apiBaseUrl,
  initialWindow = 'daily',
  limit = 10,
}: UseLeaderboardOptions): UseLeaderboardResult {
  const [windowValue, setWindowValue] = useState<LeaderboardWindow>(initialWindow)
  const [data, setData] = useState<LeaderboardResponse | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // 用 ref 记录最近一次请求的"逻辑时刻"，慢响应若过期则丢弃
  const requestIdRef = useRef(0)

  const doFetch = useCallback(
    async (target: LeaderboardWindow) => {
      const requestId = ++requestIdRef.current
      setIsLoading(true)
      try {
        const response = await fetchLeaderboard({
          baseUrl: apiBaseUrl,
          window: target,
          limit,
        })
        if (requestId !== requestIdRef.current) {
          return // 窗口已切换，丢弃这次响应
        }
        setData(response)
        setError(null)
      } catch (err) {
        if (requestId !== requestIdRef.current) {
          return
        }
        const message =
          err instanceof ApiError ? err.message : '无法加载排行榜，请稍后重试。'
        setError(message)
      } finally {
        if (requestId === requestIdRef.current) {
          setIsLoading(false)
        }
      }
    },
    [apiBaseUrl, limit],
  )

  // apiBaseUrl / window 变化时自动重拉
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    void doFetch(windowValue)
  }, [doFetch, windowValue])
  /* eslint-enable react-hooks/set-state-in-effect */

  const setWindow = useCallback((next: LeaderboardWindow) => {
    setWindowValue(next)
  }, [])

  const refresh = useCallback(async () => {
    await doFetch(windowValue)
  }, [doFetch, windowValue])

  return {
    window: windowValue,
    data,
    isLoading,
    error,
    setWindow,
    refresh,
  }
}
