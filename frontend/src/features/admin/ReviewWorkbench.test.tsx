import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { ReviewWorkbench } from './ReviewWorkbench'
import type { ReviewCandidate } from './types'

function candidate(overrides: Partial<ReviewCandidate> = {}): ReviewCandidate {
  return {
    entry_id: 'e1',
    question: '杜卿C++评分标准？',
    answer: '评分看平时表现',
    reason: '评论给出具体说法',
    reviewed_at: '2026-05-26T10:00:00Z',
    post_id: 'p1',
    post_title: '杜卿C++评分',
    post_content: '评分标准是怎样的？正文很长很长……',
    post_missing: false,
    supporting_comments: [
      { comment_id: 'c1', author_name: '甲', content: '平时做得好期末给高分', like_count: 9, featured: false },
    ],
    ignored_comments: [
      { comment_id: 'c2', author_name: '乙', content: '蹲一个', like_count: 0, featured: false },
    ],
    ...overrides,
  }
}

function renderWB(overrides: Partial<Parameters<typeof ReviewWorkbench>[0]> = {}) {
  const props = {
    candidates: [candidate()],
    loading: false,
    error: '',
    actionId: null,
    onApprove: vi.fn().mockResolvedValue(undefined),
    onReject: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  }
  render(<ReviewWorkbench {...props} />)
  return props
}

describe('ReviewWorkbench', () => {
  it('展示原帖、评论原文、AI 草稿', () => {
    renderWB()
    expect(screen.getByText('杜卿C++评分')).toBeTruthy()
    expect(screen.getByText(/正文很长/)).toBeTruthy()
    // 评论原文（不是 comment_id）
    expect(screen.getByText('平时做得好期末给高分')).toBeTruthy()
    // 草稿在可编辑 textarea 里
    expect(screen.getByDisplayValue('杜卿C++评分标准？')).toBeTruthy()
    expect(screen.getByDisplayValue('评分看平时表现')).toBeTruthy()
  })

  it('空候选显示完成提示', () => {
    renderWB({ candidates: [] })
    expect(screen.getByText(/没有待审候选/)).toBeTruthy()
  })

  it('批准时带上默认勾选的精选评论 id', () => {
    const props = renderWB()
    fireEvent.click(screen.getByText(/批准入库/))
    expect(props.onApprove).toHaveBeenCalledWith('e1', expect.objectContaining({
      featuredCommentIds: ['c1'],
    }))
  })

  it('改了草稿后批准会带上新问题/答案', () => {
    const props = renderWB()
    fireEvent.change(screen.getByDisplayValue('评分看平时表现'), {
      target: { value: '评分主要看平时表现，期末占比小' },
    })
    fireEvent.click(screen.getByText(/批准入库/))
    expect(props.onApprove).toHaveBeenCalledWith('e1', expect.objectContaining({
      answer: '评分主要看平时表现，期末占比小',
    }))
  })

  it('驳回走二次确认', () => {
    const props = renderWB()
    fireEvent.click(screen.getByText('✗ 驳回'))
    fireEvent.click(screen.getByText('确认驳回'))
    expect(props.onReject).toHaveBeenCalledWith('e1', undefined)
  })

  it('原帖被删时显示提示', () => {
    renderWB({ candidates: [candidate({ post_missing: true })] })
    expect(screen.getByText(/原帖已被删除/)).toBeTruthy()
  })

  it('多条候选可通过下一条切换', () => {
    renderWB({
      candidates: [
        candidate({ entry_id: 'e1', question: '问题一' }),
        candidate({ entry_id: 'e2', question: '问题二' }),
      ],
    })
    expect(screen.getByText('第 1 / 2 条')).toBeTruthy()
    fireEvent.click(screen.getByText('下一条 →'))
    expect(screen.getByText('第 2 / 2 条')).toBeTruthy()
    expect(screen.getByDisplayValue('问题二')).toBeTruthy()
  })
})
