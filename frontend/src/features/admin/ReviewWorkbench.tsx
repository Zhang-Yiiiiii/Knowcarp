// 审核工作区：百词斩式逐条精审待审候选。
// 一次聚焦一条，大卡片把决策所需的一切摊开——原帖全文、评论原文（采纳/忽略）、
// AI 草稿（可编辑）、AI 理由。长文一律用可滚动容器 / textarea，不省略不撑爆。

import { useState } from 'react'
import type { CandidateComment, ReviewCandidate } from './types'

interface ReviewWorkbenchProps {
  candidates: ReviewCandidate[]
  loading: boolean
  error: string
  actionId: string | null
  onApprove: (
    entryId: string,
    opts: { featuredCommentIds?: string[]; question?: string; answer?: string },
  ) => Promise<void>
  onReject: (entryId: string, reason?: string) => Promise<void>
}

export function ReviewWorkbench({
  candidates,
  loading,
  error,
  actionId,
  onApprove,
  onReject,
}: ReviewWorkbenchProps) {
  const [rawIndex, setIndex] = useState(0)
  // 候选数变化（批准/驳回后移除一条）后渲染时直接夹紧游标，避免 effect 内 setState
  const index = candidates.length === 0 ? 0 : Math.min(rawIndex, candidates.length - 1)

  if (loading && candidates.length === 0) {
    return <div className="workbench-empty">加载待审候选中…</div>
  }
  if (error) {
    return <div className="admin-error">{error}</div>
  }
  if (candidates.length === 0) {
    return (
      <div className="workbench-empty">
        🎉 没有待审候选了。LLM 审核出有价值的帖子问答后会出现在这里。
      </div>
    )
  }

  const current = candidates[Math.min(index, candidates.length - 1)]

  return (
    <div className="workbench">
      <div className="workbench-nav">
        <div className="workbench-progress">
          {candidates.map((c, i) => (
            <button
              key={c.entry_id}
              className={`workbench-dot${i === index ? ' workbench-dot--active' : ''}`}
              aria-label={`第 ${i + 1} 条`}
              onClick={() => setIndex(i)}
            />
          ))}
        </div>
        <span className="workbench-counter">
          第 {index + 1} / {candidates.length} 条
        </span>
        <div className="workbench-nav-btns">
          <button
            className="admin-btn admin-btn-sm"
            disabled={index <= 0}
            onClick={() => setIndex((i) => Math.max(0, i - 1))}
          >
            ← 上一条
          </button>
          <button
            className="admin-btn admin-btn-sm"
            disabled={index >= candidates.length - 1}
            onClick={() => setIndex((i) => Math.min(candidates.length - 1, i + 1))}
          >
            下一条 →
          </button>
        </div>
      </div>

      <ReviewCard
        key={current.entry_id}
        candidate={current}
        busy={actionId === current.entry_id}
        onApprove={onApprove}
        onReject={onReject}
      />
    </div>
  )
}

function ReviewCard({
  candidate,
  busy,
  onApprove,
  onReject,
}: {
  candidate: ReviewCandidate
  busy: boolean
  onApprove: ReviewWorkbenchProps['onApprove']
  onReject: ReviewWorkbenchProps['onReject']
}) {
  const [question, setQuestion] = useState(candidate.question)
  const [answer, setAnswer] = useState(candidate.answer)
  // 默认勾选 LLM 采纳的评论作为精选
  const [featured, setFeatured] = useState<Set<string>>(
    () => new Set(candidate.supporting_comments.map((c) => c.comment_id)),
  )
  const [showIgnored, setShowIgnored] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [rejectReason, setRejectReason] = useState('')

  const edited = question !== candidate.question || answer !== candidate.answer

  const toggleFeatured = (id: string) =>
    setFeatured((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const handleApprove = () =>
    onApprove(candidate.entry_id, {
      featuredCommentIds: Array.from(featured),
      question: edited ? question.trim() : undefined,
      answer: edited ? answer.trim() : undefined,
    })

  return (
    <article className="review-card">
      {/* 原帖 */}
      <section className="review-card-section">
        <div className="review-card-label">📋 原帖</div>
        {candidate.post_missing ? (
          <div className="review-card-warn">原帖已被删除，仅凭草稿与评论快照审核</div>
        ) : (
          <>
            <div className="review-card-post-title">{candidate.post_title ?? '（无标题）'}</div>
            <div className="review-card-scroll review-card-post-content">
              {candidate.post_content ?? '（无正文）'}
            </div>
          </>
        )}
      </section>

      {/* 评论原文 */}
      <section className="review-card-section">
        <div className="review-card-label">💬 评论原文</div>
        {candidate.supporting_comments.length === 0 ? (
          <div className="review-card-muted">AI 没有采纳任何评论</div>
        ) : (
          <ul className="review-comment-list">
            {candidate.supporting_comments.map((c) => (
              <CommentRow
                key={c.comment_id}
                comment={c}
                tone="ok"
                checked={featured.has(c.comment_id)}
                onToggle={() => toggleFeatured(c.comment_id)}
              />
            ))}
          </ul>
        )}
        {candidate.ignored_comments.length > 0 && (
          <div className="review-ignored">
            <button
              className="review-ignored-toggle"
              onClick={() => setShowIgnored((v) => !v)}
            >
              {showIgnored ? '▾' : '▸'} AI 忽略的 {candidate.ignored_comments.length} 条评论
            </button>
            {showIgnored && (
              <ul className="review-comment-list">
                {candidate.ignored_comments.map((c) => (
                  <CommentRow key={c.comment_id} comment={c} tone="muted" />
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      {/* AI 草稿（可编辑可滚动） */}
      <section className="review-card-section">
        <div className="review-card-label">
          ✍️ 入库草稿（可直接改）{edited && <span className="review-edited-tag">已修改</span>}
        </div>
        <label className="review-field">
          <span>问题</span>
          <textarea
            className="review-textarea review-textarea--question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            rows={2}
          />
        </label>
        <label className="review-field">
          <span>答案</span>
          <textarea
            className="review-textarea review-textarea--answer"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            rows={5}
          />
        </label>
        <div className="review-card-reason">💡 AI 判断有价值：{candidate.reason}</div>
      </section>

      {/* 操作 */}
      <footer className="review-card-actions">
        {rejecting ? (
          <div className="review-reject-row">
            <input
              className="admin-reject-input"
              placeholder="驳回原因（可选）"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              autoFocus
            />
            <button
              className="admin-btn admin-btn-danger"
              disabled={busy}
              onClick={() => onReject(candidate.entry_id, rejectReason || undefined)}
            >
              确认驳回
            </button>
            <button className="admin-btn" onClick={() => { setRejecting(false); setRejectReason('') }}>
              取消
            </button>
          </div>
        ) : (
          <>
            <button
              className="admin-btn admin-btn-danger"
              disabled={busy}
              onClick={() => setRejecting(true)}
            >
              ✗ 驳回
            </button>
            <button
              className="admin-btn admin-btn-success"
              disabled={busy || !question.trim() || !answer.trim()}
              onClick={handleApprove}
            >
              {busy ? '处理中…' : `✓ 批准入库（精选 ${featured.size} 条评论）`}
            </button>
          </>
        )}
      </footer>
    </article>
  )
}

function CommentRow({
  comment,
  tone,
  checked,
  onToggle,
}: {
  comment: CandidateComment
  tone: 'ok' | 'muted'
  checked?: boolean
  onToggle?: () => void
}) {
  return (
    <li className={`review-comment review-comment--${tone}`}>
      <div className="review-comment-head">
        <span className="review-comment-author">{comment.author_name}</span>
        <span className="review-comment-likes">♡ {comment.like_count}</span>
        {onToggle && (
          <label className="review-comment-feature">
            <input type="checkbox" checked={!!checked} onChange={onToggle} />
            设为精选
          </label>
        )}
      </div>
      <div className="review-card-scroll review-comment-text">{comment.content}</div>
    </li>
  )
}
