// 排行榜面板：顶部三个时间窗 tab + top-N 热门提问列表。
// 点击条目调 onItemClick，由父组件决定是填入输入框还是直接发送。

import { useLeaderboard } from './useLeaderboard'
import type {
  LeaderboardItem,
  LeaderboardWindow,
} from '../../api/leaderboard'

const WINDOW_TABS: ReadonlyArray<{ value: LeaderboardWindow; label: string }> = [
  { value: 'daily', label: '日' },
  { value: 'weekly', label: '周' },
  { value: 'monthly', label: '月' },
]

/** 把 ISO 时间转成"X 分钟前 / X 小时前"的相对描述。 */
function formatRelativeTime(iso: string | null): string | null {
  if (!iso) {
    return null
  }
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) {
    return null
  }
  const diffMs = Date.now() - then
  const diffMin = Math.floor(diffMs / 60000)
  if (diffMin < 1) {
    return '刚刚更新'
  }
  if (diffMin < 60) {
    return `${diffMin} 分钟前更新`
  }
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) {
    return `${diffHr} 小时前更新`
  }
  const diffDay = Math.floor(diffHr / 24)
  return `${diffDay} 天前更新`
}

interface LeaderboardPanelProps {
  apiBaseUrl: string
  /** 用户点击榜单条目时的回调，参数是该条目的样例问题文本。 */
  onItemClick: (sampleQuestion: string) => void
}

export function LeaderboardPanel({
  apiBaseUrl,
  onItemClick,
}: LeaderboardPanelProps) {
  const { window, data, isLoading, error, setWindow } = useLeaderboard({
    apiBaseUrl,
  })

  const items = data?.items ?? []
  const updatedLabel = formatRelativeTime(data?.computed_at ?? null)

  return (
    <aside className="leaderboard-panel" aria-label="问的最多">
      <header className="leaderboard-header">
        <div className="leaderboard-title-row">
          <h2 className="leaderboard-title">问的最多</h2>
          {data?.data_source === 'synthetic' && (
            <span
              className="leaderboard-source-badge"
              title="真实历史不足时显示的兜底示例"
            >
              示例
            </span>
          )}
        </div>
        <div className="leaderboard-tabs" role="tablist">
          {WINDOW_TABS.map((tab) => (
            <button
              key={tab.value}
              type="button"
              role="tab"
              aria-selected={window === tab.value}
              className={
                window === tab.value
                  ? 'leaderboard-tab leaderboard-tab--active'
                  : 'leaderboard-tab'
              }
              onClick={() => setWindow(tab.value)}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </header>

      <div className="leaderboard-body">
        {error && (
          <p className="leaderboard-error" role="alert">
            {error}
          </p>
        )}

        {isLoading && items.length === 0 && (
          <p className="leaderboard-empty">加载中…</p>
        )}

        {!isLoading && !error && items.length === 0 && (
          <p className="leaderboard-empty">该时间窗暂无提问</p>
        )}

        {items.length > 0 && (
          <ol className="leaderboard-list">
            {items.map((item) => (
              <LeaderboardRow
                key={item.rank}
                item={item}
                onClick={() => onItemClick(item.sample_question)}
              />
            ))}
          </ol>
        )}
      </div>

      {updatedLabel && (
        <footer className="leaderboard-footer">{updatedLabel}</footer>
      )}
    </aside>
  )
}

interface LeaderboardRowProps {
  item: LeaderboardItem
  onClick: () => void
}

function LeaderboardRow({ item, onClick }: LeaderboardRowProps) {
  return (
    <li className="leaderboard-row">
      <button type="button" className="leaderboard-row-button" onClick={onClick}>
        <span
          className={
            item.rank <= 3
              ? 'leaderboard-rank leaderboard-rank--top'
              : 'leaderboard-rank'
          }
        >
          {item.rank}
        </span>
        <span className="leaderboard-text">{item.representative}</span>
        <span className="leaderboard-count" aria-label={`被问了 ${item.count} 次`}>
          {item.count}
        </span>
      </button>
    </li>
  )
}
