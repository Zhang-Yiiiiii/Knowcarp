// 帖子板块：占位页。后端提供帖子接口后再实现具体功能。

import { PostsIcon } from '../components/icons'

export function PostsPage() {
  return (
    <section className="page placeholder-page" aria-label="帖子">
      <header className="page-header">
        <div>
          <h1 className="page-title">帖子</h1>
          <p className="page-subtitle">校园交流社区</p>
        </div>
      </header>

      <div className="placeholder-card" role="status">
        <span className="placeholder-icon" aria-hidden="true">
          <PostsIcon width={30} height={30} />
        </span>
        <p className="placeholder-title">帖子功能开发中</p>
        <p className="placeholder-hint">
          该板块将在后端提供帖子相关接口后开放，敬请期待。
        </p>
      </div>
    </section>
  )
}
