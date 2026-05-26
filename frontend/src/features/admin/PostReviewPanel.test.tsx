import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { PostReviewPanel } from './PostReviewPanel'
import type { PostReviewLog } from './types'

const valuableLog: PostReviewLog = {
  id: 'r1',
  post_id: 'p1',
  reviewed_at: '2026-05-26T10:00:00Z',
  comment_count: 3,
  verdict: 'valuable',
  reason: '评论里有确切答案',
  draft_title: '体测时间',
  draft_content: '今年体测在第 12 周',
  draft_board: 'service',
  knowledge_entry_id: 'e1',
  ingested: false,
  entry_status: 'pending',
  reviewed_comment_ids: ['c-1', 'c-2', 'c-3'],
  supporting_comment_ids: ['c-3'],
  ignored_comment_ids: ['c-1', 'c-2'],
}

function renderPanel(overrides: Partial<Parameters<typeof PostReviewPanel>[0]> = {}) {
  const props = {
    logs: [valuableLog],
    total: 1,
    page: 1,
    pageSize: 10,
    loading: false,
    running: false,
    error: '',
    onRun: vi.fn(),
    onPageChange: vi.fn(),
    ...overrides,
  }
  render(<PostReviewPanel {...props} />)
  return props
}

describe('PostReviewPanel', () => {
  it('渲染审核记录的判定、理由与草稿', () => {
    renderPanel()
    expect(screen.getByText('有价值')).toBeTruthy()
    expect(screen.getByText('评论里有确切答案')).toBeTruthy()
    expect(screen.getByText('体测时间')).toBeTruthy()
    expect(screen.getByText('待审批')).toBeTruthy()
  })

  it('点击运行按钮触发 onRun', () => {
    const props = renderPanel({ logs: [] })
    fireEvent.click(screen.getByText('立即运行一轮审核'))
    expect(props.onRun).toHaveBeenCalledTimes(1)
  })

  it('审核进行中时按钮禁用且显示审核中', () => {
    renderPanel({ running: true })
    const btn = screen.getByText('审核中…') as HTMLButtonElement
    expect(btn.disabled).toBe(true)
  })

  it('已入库的记录显示已入库状态', () => {
    renderPanel({ logs: [{ ...valuableLog, ingested: true, entry_status: 'approved' }] })
    expect(screen.getByText('已入库')).toBeTruthy()
  })

  it('reject 后按 entry_status 显示已驳回（而不是停留在待审批）', () => {
    renderPanel({ logs: [{ ...valuableLog, entry_status: 'rejected' }] })
    expect(screen.getByText('已驳回')).toBeTruthy()
    expect(screen.queryByText('待审批')).toBeNull()
  })

  it('点行展开，显示采纳/忽略评论 id', () => {
    renderPanel()
    fireEvent.click(screen.getByText('评论里有确切答案'))
    expect(screen.getByText('✓ 采纳：')).toBeTruthy()
    expect(screen.getByText('✗ 忽略：')).toBeTruthy()
    expect(screen.getByText('c-3')).toBeTruthy()
    expect(screen.getByText('c-1')).toBeTruthy()
    expect(screen.getByText('c-2')).toBeTruthy()
  })

  it('展开行后再点收起', () => {
    renderPanel()
    const reasonCell = screen.getByText('评论里有确切答案')
    fireEvent.click(reasonCell)
    expect(screen.queryByText('✓ 采纳：')).toBeTruthy()
    fireEvent.click(reasonCell)
    expect(screen.queryByText('✓ 采纳：')).toBeNull()
  })
})
