// 「我贡献的待回答帖」本地登记表。
//
// 用户系统尚未上线（无鉴权、无通知通道），暂时无法做真正的「新回复提醒」。
// 这里先把发出去的求助帖记在 localStorage，等用户系统上线后即可据此实装：
// 轮询这些 postId 的评论数，发现增长就提醒。详见记忆 knowcarp-contribution-push。

const STORAGE_KEY = 'knowcarp.pending_posts'

export interface PendingPost {
  postId: string
  userId: string
  title: string
  /** 登记时的评论数，作为「是否有新回复」的基线。 */
  commentCount: number
  createdAt: string
  /** 登记时间（ISO），便于将来清理过期登记。 */
  recordedAt: string
}

/** 读取全部待回答帖登记；存储损坏时安全回退为空数组。 */
export function readPendingPosts(): PendingPost[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) {
      return []
    }
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? (parsed as PendingPost[]) : []
  } catch {
    return []
  }
}

/** 登记一条待回答帖（按 postId 去重，新登记置顶）。 */
export function recordPendingPost(
  entry: Omit<PendingPost, 'recordedAt'>,
): void {
  try {
    const next: PendingPost = { ...entry, recordedAt: new Date().toISOString() }
    const existing = readPendingPosts().filter((item) => item.postId !== entry.postId)
    localStorage.setItem(STORAGE_KEY, JSON.stringify([next, ...existing]))
  } catch {
    // localStorage 不可用（隐私模式等）时静默跳过，不影响发帖主流程。
  }
}
