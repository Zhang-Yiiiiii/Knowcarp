import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MessageList } from './MessageList'
import type { ChatMessage } from './types'

describe('MessageList 附件渲染', () => {
  it('图片附件直接渲染为可预览图片，并隐藏持久化的附件摘要文本', () => {
    const messages: ChatMessage[] = [
      {
        id: 'msg-user-1',
        role: 'user',
        content: '附件：\n- photo.png：用户上传图片《photo.png》。',
        status: 'sent',
        createdAt: '2026-05-29T12:00:00Z',
        attachments: [
          {
            id: 'att-image-1',
            kind: 'image',
            mimeType: 'image/png',
            fileName: 'photo.png',
            fileSize: 128,
            summary: '用户上传图片《photo.png》。',
            extractedText: '',
            createdAt: '2026-05-29T12:00:00Z',
            contentUrl: 'http://api.test/chat/attachments/att-image-1/content?user_id=web-1',
          },
        ],
      },
    ]

    render(<MessageList messages={messages} isSending={false} />)

    expect(screen.getByRole('img', { name: 'photo.png' })).toHaveAttribute(
      'src',
      'http://api.test/chat/attachments/att-image-1/content?user_id=web-1',
    )
    expect(screen.queryByText(/附件：/)).not.toBeInTheDocument()
  })

  it('非图片附件显示为文件卡片，并保留用户正文', () => {
    const messages: ChatMessage[] = [
      {
        id: 'msg-user-2',
        role: 'user',
        content: '请阅读这个附件\n附件：\n- guide.pdf：校园办事指南 PDF 摘要',
        status: 'sent',
        createdAt: '2026-05-29T12:01:00Z',
        attachments: [
          {
            id: 'att-pdf-1',
            kind: 'pdf',
            mimeType: 'application/pdf',
            fileName: 'guide.pdf',
            fileSize: 4096,
            summary: '校园办事指南 PDF 摘要',
            extractedText: '......',
            createdAt: '2026-05-29T12:01:00Z',
            contentUrl: 'http://api.test/chat/attachments/att-pdf-1/content?user_id=web-1',
          },
        ],
      },
    ]

    render(<MessageList messages={messages} isSending={false} />)

    expect(screen.getByText('请阅读这个附件')).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: /guide.pdf/i }),
    ).toHaveAttribute(
      'href',
      'http://api.test/chat/attachments/att-pdf-1/content?user_id=web-1',
    )
    expect(screen.getByText('PDF 文件')).toBeInTheDocument()
  })

  it('Word 附件显示为文件卡片并标注为 Word 文档', () => {
    const messages: ChatMessage[] = [
      {
        id: 'msg-user-3',
        role: 'user',
        content: '请查看 Word 附件',
        status: 'sent',
        createdAt: '2026-05-29T12:02:00Z',
        attachments: [
          {
            id: 'att-docx-1',
            kind: 'docx',
            mimeType:
              'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            fileName: 'guide.docx',
            fileSize: 4096,
            summary: 'Word 摘要',
            extractedText: 'Word 正文',
            createdAt: '2026-05-29T12:02:00Z',
            contentUrl: 'http://api.test/chat/attachments/att-docx-1/content?user_id=web-1',
          },
        ],
      },
    ]

    render(<MessageList messages={messages} isSending={false} />)

    expect(screen.getByRole('link', { name: /guide.docx/i })).toHaveAttribute(
      'href',
      'http://api.test/chat/attachments/att-docx-1/content?user_id=web-1',
    )
    expect(screen.getByText('Word 文档')).toBeInTheDocument()
  })
})