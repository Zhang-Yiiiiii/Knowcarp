// 新增 / 编辑条目表单

import { useEffect, useState } from 'react'
import type { EntryFormData } from './types'

interface EntryFormProps {
  initial?: Partial<EntryFormData>
  loading?: boolean
  onSubmit: (data: EntryFormData) => void
  onCancel: () => void
}

export function EntryForm({ initial, loading, onSubmit, onCancel }: EntryFormProps) {
  const [question, setQuestion] = useState(initial?.question ?? '')
  const [answer, setAnswer] = useState(initial?.answer ?? '')
  const [keywords, setKeywords] = useState(initial?.keywords ?? '')

  // 编辑条目时从 initial 回填表单，标准受控组件模式
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (initial) {
      setQuestion(initial.question ?? '')
      setAnswer(initial.answer ?? '')
      setKeywords(initial.keywords ?? '')
    }
  }, [initial])
  /* eslint-enable react-hooks/set-state-in-effect */

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!question.trim() || !answer.trim()) return
    onSubmit({ question: question.trim(), answer: answer.trim(), keywords })
    setQuestion('')
    setAnswer('')
    setKeywords('')
  }

  return (
    <form className="admin-form" onSubmit={handleSubmit}>
      <label className="admin-field">
        <span>问题</span>
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="例如：食堂几点关门？"
          disabled={loading}
        />
      </label>
      <label className="admin-field">
        <span>回答</span>
        <textarea
          rows={4}
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          placeholder="输入回答内容…"
          disabled={loading}
        />
      </label>
      <label className="admin-field">
        <span>关键词（逗号分隔）</span>
        <input
          type="text"
          value={keywords}
          onChange={(e) => setKeywords(e.target.value)}
          placeholder="食堂, 营业时间"
          disabled={loading}
        />
      </label>
      <div className="admin-form-actions">
        <button type="submit" className="admin-btn admin-btn-primary" disabled={loading}>
          {loading ? '提交中…' : initial?.question ? '保存修改' : '新增条目'}
        </button>
        <button type="button" className="admin-btn" onClick={onCancel} disabled={loading}>
          取消
        </button>
      </div>
    </form>
  )
}
