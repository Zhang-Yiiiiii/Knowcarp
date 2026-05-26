// approve 时的「精选评论」候选弹层：拉对应帖子的评论 + 复选框，预勾 LLM supporting。
// admin 可以再次勾选 / 取消，确认 approve 时把勾选的 comment id 列表传后端，标 featured。

import { useEffect, useMemo, useState } from 'react'
import { fetchPostComments } from '../../api/postsApi'
import { ApiError } from '../../api/client'
import type { PostCommentResponse } from '../../api/types'

interface ApproveCandidatePickerProps {
  baseUrl: string
  postId: string
  supportingIds: string[]
  onConfirm: (featuredCommentIds: string[]) => Promise<void>
  onCancel: () => void
}

export function ApproveCandidatePicker({
  baseUrl,
  postId,
  supportingIds,
  onConfirm,
  onCancel,
}: ApproveCandidatePickerProps) {
  const [comments, setComments] = useState<PostCommentResponse[] | null>(null)
  const [loadError, setLoadError] = useState('')
  const [selected, setSelected] = useState<Set<string>>(() => new Set(supportingIds))
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    let aborted = false
    fetchPostComments(baseUrl, postId)
      .then((res) => {
        if (aborted) return
        setComments(res.items)
        setLoadError('')
      })
      .catch((e) => {
        if (aborted) return
        setLoadError(e instanceof ApiError ? e.message : '加载评论失败')
        setComments([])
      })
    return () => {
      aborted = true
    }
  }, [baseUrl, postId])

  // 把顶层评论 + 一层 reply 都展开成 flat 列表，统一勾选
  const flatComments = useMemo<PostCommentResponse[]>(() => {
    if (!comments) return []
    const out: PostCommentResponse[] = []
    for (const c of comments) {
      out.push(c)
      for (const reply of c.replies ?? []) out.push(reply)
    }
    return out
  }, [comments])

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleConfirm = async () => {
    setSubmitting(true)
    try {
      await onConfirm(Array.from(selected))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="approve-picker">
      <div className="approve-picker-header">
        <strong>勾选要标为「精选评论」的评论</strong>
        <span className="approve-picker-hint">
          预勾的是 LLM 综合答案时采纳的评论。批准后这些评论会在帖子下置顶 + 显示精选徽章。
        </span>
      </div>

      {loadError && <div className="admin-error">{loadError}</div>}

      <ul className="approve-picker-list">
        {comments === null ? (
          <li className="approve-picker-empty">加载评论中…</li>
        ) : flatComments.length === 0 ? (
          <li className="approve-picker-empty">这个帖子还没有评论可标</li>
        ) : (
          flatComments.map((c) => {
            const checked = selected.has(c.comment_id)
            const isReply = c.parent_comment_id !== null
            const wasSupporting = supportingIds.includes(c.comment_id)
            return (
              <li
                key={c.comment_id}
                className={`approve-picker-item ${isReply ? 'approve-picker-item--reply' : ''}`}
              >
                <label>
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggle(c.comment_id)}
                  />
                  <span className="approve-picker-text">
                    {isReply && <span className="approve-picker-reply-prefix">回复：</span>}
                    {c.content}
                  </span>
                  {wasSupporting && (
                    <span className="approve-picker-badge">LLM 采纳</span>
                  )}
                </label>
              </li>
            )
          })
        )}
      </ul>

      <div className="approve-picker-actions">
        <button
          type="button"
          className="admin-btn admin-btn-sm admin-btn-success"
          disabled={submitting || comments === null}
          onClick={handleConfirm}
        >
          {submitting ? '批准中…' : `批准并精选 ${selected.size} 条评论`}
        </button>
        <button
          type="button"
          className="admin-btn admin-btn-sm"
          disabled={submitting}
          onClick={onCancel}
        >
          取消
        </button>
      </div>
    </div>
  )
}
