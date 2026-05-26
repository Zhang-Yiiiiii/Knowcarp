// 用户管理面板 — 列表 / 搜索 / 角色切换 / 禁用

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
  onPageChange: (page: number) => void
  onSetRole: (userId: number, role: string) => void
  onDisable: (userId: number) => void
}

export function UserManagement(props: Props) {
  const {
    users, total, page, pageSize, loading, error,
    search, onSearch, status, onStatusFilter,
    onPageChange, onSetRole, onDisable,
  } = props
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="admin-table-wrapper">
      {/* 搜索工具栏 */}
      <div className="admin-table-toolbar">
        <div className="admin-table-search">
          <input
            type="text"
            value={search}
            onChange={(e) => onSearch(e.target.value)}
            placeholder="搜索用户名或显示名…"
            className="admin-search-input"
          />
        </div>
        <div className="admin-table-meta">
          <select
            value={status}
            onChange={(e) => onStatusFilter(e.target.value)}
            className="admin-status-select"
          >
            <option value="">全部状态</option>
            <option value="active">正常</option>
            <option value="disabled">已禁用</option>
          </select>
          <span className="admin-table-total">共 {total} 个用户</span>
        </div>
      </div>

      {/* 错误 */}
      {error && <div className="admin-error">{error}</div>}

      {/* 表格 */}
      <div className="admin-table-container">
        <table className="admin-table">
          <thead>
            <tr>
              <th style={{ width: 60 }}>ID</th>
              <th>用户名</th>
              <th>显示名</th>
              <th style={{ width: 80 }}>角色</th>
              <th style={{ width: 90 }}>状态</th>
              <th style={{ width: 140 }}>注册时间</th>
              <th style={{ width: 140 }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {loading && users.length === 0 && (
              Array.from({ length: 5 }).map((_, i) => (
                <tr key={`skel-${i}`} className="admin-skeleton-row">
                  {Array.from({ length: 7 }).map((__, j) => (
                    <td key={j}><span className="admin-skeleton" /></td>
                  ))}
                </tr>
              ))
            )}
            {!loading && users.length === 0 && (
              <tr>
                <td colSpan={7}>
                  <div className="admin-empty">
                    <UsersIcon width={36} height={36} strokeWidth={1.2} />
                    <p>{search ? '没有匹配的用户' : '暂无用户'}</p>
                  </div>
                </td>
              </tr>
            )}
            {users.map((u) => (
              <tr key={u.id}>
                <td className="admin-cell-mono">{u.id}</td>
                <td className="admin-cell-name">{u.username}</td>
                <td>{u.display_name || '-'}</td>
                <td>
                  <select
                    value={u.role}
                    onChange={(e) => onSetRole(u.id, e.target.value)}
                    className="admin-role-select"
                  >
                    <option value="user">用户</option>
                    <option value="admin">管理员</option>
                  </select>
                </td>
                <td>
                  <span className={`admin-badge admin-badge--${u.role === 'admin' ? 'admin' : 'approved'}`}>
                    {u.role === 'admin' ? '管理员' : '用户'}
                  </span>
                </td>
                <td className="admin-cell-mono">{u.created_at?.slice(0, 10) || '-'}</td>
                <td>
                  <button
                    className="admin-action-btn admin-action-btn--danger"
                    onClick={() => onDisable(u.id)}
                    disabled={u.role === 'admin'}
                    title={u.role === 'admin' ? '不能禁用管理员' : '禁用该用户'}
                  >
                    禁用
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* 分页 */}
      {totalPages > 1 && (
        <div className="admin-pagination">
          <button
            className="admin-page-btn"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            上一页
          </button>
          <span className="admin-page-info">{page} / {totalPages}</span>
          <button
            className="admin-page-btn"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
          >
            下一页
          </button>
        </div>
      )}
    </div>
  )
}
