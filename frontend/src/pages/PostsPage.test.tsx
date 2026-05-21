import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { PostsPage } from './PostsPage'

describe('PostsPage', () => {
  it('展示帖子板块标题与"开发中"占位信息', () => {
    render(<PostsPage />)

    expect(screen.getByRole('heading', { name: '帖子' })).toBeInTheDocument()
    expect(screen.getByText('帖子功能开发中')).toBeInTheDocument()
  })
})
