// 帖子占位弹窗：用于评论区和发布提问入口。

import type { ReactNode } from 'react'

interface PostModalProps {
  title: string
  children: ReactNode
  onClose: () => void
}

export function PostModal({ title, children, onClose }: PostModalProps) {
  return (
    <div className="post-modal-backdrop">
      <section aria-label={title} aria-modal="true" className="post-modal" role="dialog">
        <header className="post-modal-header">
          <h2>{title}</h2>
          <button
            aria-label="关闭弹窗"
            className="post-modal-close"
            type="button"
            onClick={onClose}
          >
            ×
          </button>
        </header>
        <div className="post-modal-body">{children}</div>
      </section>
    </div>
  )
}
