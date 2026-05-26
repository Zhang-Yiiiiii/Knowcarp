// 管理员后台 — LobeChat 风格侧边栏 + 内容区布局
// Ref: lobehub/lobe-chat 侧边栏导航 + ant-design/pro-components ProTable actionRef 模式
//
// 审核相关重组为「审核工作区」（逐条精审待审候选，带原帖/评论/草稿全上下文）+
// 「审核日志」（只读历史轨迹，含被判无价值的）。运行入口在工作区顶部。
// 「用户管理」由 v2 认证系统引入，admin 视角的卡片行 + 角色筛选 + 禁用。

import type { ReactNode } from 'react'
import { useState } from 'react'
import { BookIcon, ClipboardIcon, ServerIcon, SparkleIcon, UsersIcon } from '../components/icons'
import { EntryForm } from '../features/admin/EntryForm'
import { EntryTable } from '../features/admin/EntryTable'
import { ReviewWorkbench } from '../features/admin/ReviewWorkbench'
import { PostReviewPanel } from '../features/admin/PostReviewPanel'
import { UserManagement } from '../features/admin/UserManagement'
import { useAdminEntries } from '../features/admin/useAdminEntries'
import { useAdminUsers } from '../features/admin/useAdminUsers'
import { usePostReview } from '../features/admin/usePostReview'
import { useReviewWorkbench } from '../features/admin/useReviewWorkbench'
import { useAuth } from '../features/auth/useAuth'
import { useToast } from '../components/toast'

type Tab = 'entries' | 'workbench' | 'log' | 'users' | 'crawler'

interface SidebarItem {
  key: Tab
  label: string
  icon: ReactNode
  count?: number
}

export function AdminPage() {
  const [tab, setTab] = useState<Tab>('entries')
  const { username } = useAuth()
  const { toast } = useToast()

  const allEntries = useAdminEntries({ pageSize: 10 })
  const adminUsers = useAdminUsers()
  const postReview = usePostReview({ pageSize: 10 })
  const workbench = useReviewWorkbench()

  const llmMissing = postReview.status !== null && !postReview.status.llm_configured

  const sidebar: SidebarItem[] = [
    { key: 'entries', label: '知识条目', icon: <BookIcon /> },
    { key: 'workbench', label: '审核工作区', icon: <ClipboardIcon />, count: workbench.candidates.length },
    { key: 'log', label: '审核日志', icon: <SparkleIcon /> },
    { key: 'users', label: '用户管理', icon: <UsersIcon /> },
    { key: 'crawler', label: '爬虫管理', icon: <ServerIcon /> },
  ]

  const runReview = async () => {
    const result = await postReview.run()
    toast('success', `审核完成：扫描 ${result.scanned} 个帖子，新增 ${result.valuable} 条候选`)
    await workbench.reload()
  }

  return (
    <div className="admin-layout">
      <aside className="admin-sidebar">
        <div className="admin-sidebar-header">
          <span className="admin-sidebar-title">管理后台</span>
        </div>
        <nav className="admin-sidebar-nav">
          {sidebar.map((item) => (
            <button
              key={item.key}
              className={`admin-sidebar-item ${tab === item.key ? 'admin-sidebar-item--active' : ''}`}
              onClick={() => {
                setTab(item.key)
                if (item.key === 'entries') allEntries.reload()
                if (item.key === 'workbench') void workbench.reload()
                if (item.key === 'log') postReview.reload()
                if (item.key === 'users') adminUsers.reload()
              }}
            >
              <span className="admin-sidebar-icon">{item.icon}</span>
              <span>{item.label}</span>
              {item.count !== undefined && item.count > 0 && (
                <span className="admin-sidebar-count">{item.count}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="admin-sidebar-footer">
          <span className="admin-sidebar-user">{username}</span>
        </div>
      </aside>

      {/* 右侧内容区 */}
      <main className="admin-main">
        {tab === 'entries' && (
          <>
            <details className="admin-details">
              <summary className="admin-details-summary">+ 新增条目</summary>
              <EntryForm
                onSubmit={async (data) => {
                  const keywords = data.keywords
                    .split(/[,，]/)
                    .map((s) => s.trim())
                    .filter(Boolean)
                  await allEntries.add(data.question, data.answer, keywords)
                  toast('success', '条目已添加')
                }}
                onCancel={() => {}}
                loading={allEntries.loading}
              />
            </details>

            <EntryTable
              entries={allEntries.entries}
              total={allEntries.total}
              page={allEntries.page}
              pageSize={10}
              loading={allEntries.loading}
              error={allEntries.error}
              search={allEntries.search}
              onSearch={allEntries.onSearch}
              onPageChange={allEntries.setPage}
              onEdit={async (id, question, answer, keywords) => {
                await allEntries.edit(id, { question, answer, keywords })
                toast('success', '条目已更新')
              }}
              onDelete={async (id) => {
                await allEntries.remove(id)
                toast('success', '条目已删除')
              }}
            />
          </>
        )}

        {tab === 'workbench' && (
          <>
            <div className="workbench-toolbar">
              <p className="workbench-toolbar-hint">
                LLM 从有未审评论的帖子里挑出「有确切答案、值得沉淀」的问答，逐条交你拍板；
                批准后即进入知识库检索。
              </p>
              <button
                className="admin-btn admin-btn-success"
                disabled={postReview.running || llmMissing}
                title={llmMissing ? '后端未配置 LLM_API_KEY，无法审核' : undefined}
                onClick={runReview}
              >
                {postReview.running ? '审核中…' : '立即运行一轮审核'}
              </button>
            </div>
            {llmMissing && (
              <div className="post-review-status post-review-status--warn">
                ⚠️ 后端 <code>LLM_API_KEY</code> 未配置——后台定时审核无法启动，手动运行也会失败。
              </div>
            )}
            <ReviewWorkbench
              candidates={workbench.candidates}
              loading={workbench.loading}
              error={workbench.error}
              actionId={workbench.actionId}
              onApprove={async (id, opts) => {
                await workbench.approve(id, opts)
                toast(
                  'success',
                  opts.featuredCommentIds && opts.featuredCommentIds.length > 0
                    ? `已批准入库并精选 ${opts.featuredCommentIds.length} 条评论`
                    : '已批准入库',
                )
              }}
              onReject={async (id, reason) => {
                await workbench.reject(id, reason)
                toast('info', '已驳回')
              }}
            />
          </>
        )}

        {tab === 'log' && (
          <PostReviewPanel
            logs={postReview.logs}
            total={postReview.total}
            page={postReview.page}
            pageSize={postReview.pageSize}
            loading={postReview.loading}
            error={postReview.error}
            status={postReview.status}
            showToolbar={false}
            onRun={() => {}}
            onPageChange={postReview.setPage}
            onApprove={postReview.approve}
            onReject={postReview.reject}
            onRefresh={postReview.reload}
          />
        )}

        {tab === 'users' && (
          <UserManagement
            users={adminUsers.users}
            total={adminUsers.total}
            page={adminUsers.page}
            pageSize={adminUsers.pageSize}
            loading={adminUsers.loading}
            error={adminUsers.error}
            search={adminUsers.search}
            onSearch={adminUsers.onSearch}
            status={adminUsers.status}
            onStatusFilter={adminUsers.onStatusFilter}
            role={adminUsers.role}
            onRoleFilter={adminUsers.onRoleFilter}
            onPageChange={adminUsers.onPageChange}
            onSetRole={adminUsers.setRole}
            onDisable={adminUsers.disable}
          />
        )}

        {tab === 'crawler' && (
          <div className="admin-placeholder">
            <ServerIcon width={48} height={48} strokeWidth={1.2} />
            <h4>数据采集与更新</h4>
            <p>爬虫增量更新、站点管理与采集日志功能即将上线</p>
          </div>
        )}
      </main>
    </div>
  )
}
