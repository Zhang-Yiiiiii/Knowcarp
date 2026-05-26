// 用户管理面板 — 卡片行布局
// Ref: LobeChat user list + Linear admin member list

import type { UserItem } from '../../api/adminApi'
import { UsersIcon } from '../../components/icons'

interface Props {
  users: UserItem[]
  total: number
  page: number
  pageSize: number
  loading: boolean
  error: string
  search: string
  onSearch: (value: string) => void
  status: string
  onStatusFilter: (value: string) => void
  role: string
  onRoleFilter: (value: string) => void
  onPageChange: (page: number) => void
  onSetRole: (userId: number, role: string) => void
  onDisable: (userId: number) => void
}

function avatarInitial(user: UserItem): string {
  return (user.display_name || user.username || 'U').charAt(0).toUpperCase()
}

export function UserManagement(props: Props) {
  const {
    users, total, page, pageSize, loading, error,
    search, onSearch, status, onStatusFilter, role, onRoleFilter,
    onPageChange, onSetRole, onDisable,
  } = props
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="um-root">
      {/* 工具栏 */}
      <div className="um-toolbar">
        <input
          type="text"
          value={search}
          onChange={(e) => onSearch(e.target.value)}
          placeholder="搜索用户…"
          className="um-search"
        />
        <div className="um-toolbar-right">
          <select value={status} onChange={(e) => onStatusFilter(e.target.value)} className="um-filter">
            <option value="">全部状态</option>
            <option value="active">正常</option>
            <option value="disabled">已禁用</option>
          </select>
          <select value={role} onChange={(e) => onRoleFilter(e.target.value)} className="um-filter">
            <option value="">全部角色</option>
            <option value="user">用户</option>
            <option value="admin">管理员</option>
          </select>
          <span className="um-total">{total} 个用户</span>
        </div>
      </div>

      {error && <div className="um-error">{error}</div>}

      {/* 列表 */}
      <div className="um-list">
        {loading && users.length === 0 && (
          Array.from({ length: 4 }).map((_, i) => (
            <div key={`sk-${i}`} className="um-row um-row--skeleton">
              <div className="um-avatar-skel" />
              <div className="um-info">
                <div className="um-skel-line um-skel-line--name" />
                <div className="um-skel-line um-skel-line--meta" />
              </div>
            </div>
          ))
        )}

        {!loading && users.length === 0 && (
          <div className="um-empty">
            <UsersIcon width={40} height={40} strokeWidth={1.2} />
            <p>{search ? '没有匹配的用户' : '暂无用户'}</p>
          </div>
        )}

        {users.map((u) => (
          <div key={u.id} className={`um-row${u.role === 'admin' ? ' um-row--admin' : ''}`}>
            <div className="um-avatar">{avatarInitial(u)}</div>
            <div className="um-info">
              <div className="um-name">
                {u.display_name || u.username}
              </div>
              <div className="um-meta">
                @{u.username} · 加入于 {u.created_at?.slice(0, 10) || '-'}
              </div>
            </div>
            <span className={`um-role-badge${u.role === 'admin' ? ' um-role-badge--admin' : ''}`}>
              {u.role === 'admin' ? '管理员' : '用户'}
            </span>
            <div className="um-actions">
              <select
                value={u.role}
                onChange={(e) => onSetRole(u.id, e.target.value)}
                className="um-role-select"
              >
                <option value="user">用户</option>
                <option value="admin">管理员</option>
              </select>
              <button
                className="um-disable-btn"
                onClick={() => onDisable(u.id)}
                disabled={u.role === 'admin'}
              >
                禁用
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* 分页 */}
      {totalPages > 1 && (
        <div className="um-pagination">
          <button className="um-page-btn" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
            上一页
          </button>
          <span className="um-page-info">{page} / {totalPages}</span>
          <button className="um-page-btn" disabled={page >= totalPages} onClick={() => onPageChange(page + 1)}>
            下一页
          </button>
        </div>
      )}
    </div>
  )
}
