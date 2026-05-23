// 排行榜接口调用入口（与后端 /reco/leaderboard 契约对应）。

import { apiFetch } from './client'

/** 时间窗：日/周/月。 */
export type LeaderboardWindow = 'daily' | 'weekly' | 'monthly'

/** 数据源：真实历史 or 合成兜底（来自 FAQ 问题）。 */
export type LeaderboardDataSource = 'real' | 'synthetic'

/** 一条排行榜条目。 */
export interface LeaderboardItem {
  rank: number
  representative: string
  count: number
  sample_question: string
}

/** GET /reco/leaderboard 的响应体。 */
export interface LeaderboardResponse {
  window: LeaderboardWindow
  data_source: LeaderboardDataSource
  computed_at: string | null
  items: LeaderboardItem[]
}

export interface FetchLeaderboardParams {
  baseUrl: string
  window: LeaderboardWindow
  limit?: number
}

/** 调用 GET /reco/leaderboard，按时间窗拉取聚类后的热门提问榜。 */
export async function fetchLeaderboard(
  params: FetchLeaderboardParams,
): Promise<LeaderboardResponse> {
  const limit = params.limit ?? 10
  return apiFetch<LeaderboardResponse>(
    params.baseUrl,
    `/reco/leaderboard?window=${params.window}&limit=${limit}`,
    { method: 'GET' },
  )
}
