import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ContributionCard } from './ContributionCard'
import { createPost } from '../../api/postsApi'
import { readPendingPosts } from './pendingPosts'

vi.mock('../../api/postsApi', () => ({
  createPost: vi.fn(),
}))

const suggestion = {
  title: '今年体测是什么时间',
  content: '在博学小鲤没查到，求知道的同学解答～',
  board: 'general',
}

const publishedPost = {
  post_id: 'post-x',
  title: '今年体测是什么时间',
  board: 'general',
  content: '在博学小鲤没查到，求知道的同学解答～',
  author_name: '我',
  author_user_id: 'web-1',
  created_at: '2026-05-25T00:00:00Z',
  like_count: 0,
  comment_count: 0,
  collect_count: 0,
  liked_by_me: false,
  collected_by_me: false,
}

afterEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
})

describe('ContributionCard', () => {
  it('展示草稿预览与板块标签', () => {
    render(
      <ContributionCard
        apiBaseUrl="http://api"
        userId="web-1"
        suggestion={suggestion}
        onDismiss={vi.fn()}
      />,
    )

    expect(screen.getByText('今年体测是什么时间')).toBeInTheDocument()
    expect(screen.getByText('综合')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: '愿意，帮我发布' }),
    ).toBeInTheDocument()
  })

  it('点击愿意后发帖、登记待回答帖并倒计时跳转', async () => {
    vi.mocked(createPost).mockResolvedValue(publishedPost)
    const openPost = vi.fn()
    render(
      <ContributionCard
        apiBaseUrl="http://api"
        userId="web-1"
        suggestion={suggestion}
        onDismiss={vi.fn()}
        openPost={openPost}
        redirectDelayMs={20}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: '愿意，帮我发布' }))

    await screen.findByText('发布成功啦！')
    expect(createPost).toHaveBeenCalledWith('http://api', 'web-1', {
      title: suggestion.title,
      content: suggestion.content,
      board: 'general',
    })
    expect(readPendingPosts().some((item) => item.postId === 'post-x')).toBe(true)
    await waitFor(() =>
      expect(openPost).toHaveBeenCalledWith('/posts?highlight=post-x'),
    )
  })

  it('点击先不用了触发 onDismiss', () => {
    const onDismiss = vi.fn()
    render(
      <ContributionCard
        apiBaseUrl="http://api"
        userId="web-1"
        suggestion={suggestion}
        onDismiss={onDismiss}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: '先不用了' }))
    expect(onDismiss).toHaveBeenCalledTimes(1)
  })

  it('发布失败时提示错误并允许重试', async () => {
    vi.mocked(createPost).mockRejectedValue(new Error('boom'))
    render(
      <ContributionCard
        apiBaseUrl="http://api"
        userId="web-1"
        suggestion={suggestion}
        onDismiss={vi.fn()}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: '愿意，帮我发布' }))

    expect(await screen.findByText('发布失败，请稍后重试。')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '重试发布' })).toBeInTheDocument()
  })
})
