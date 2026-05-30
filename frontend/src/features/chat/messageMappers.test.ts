import { describe, expect, it } from 'vitest'
import { mapConversationMessages } from './messageMappers'

describe('mapConversationMessages', () => {
  it('纯附件用户消息只保留附件，不保留补充说明文本', () => {
    const messages = mapConversationMessages([
      {
        message_id: 'msg-user-1',
        role: 'user',
        content: '附件：\n- guide.pdf：校园办事指南 PDF 摘要',
        created_at: '2026-05-30T12:00:00Z',
        attachments: [
          {
            attachment_id: 'att-1',
            kind: 'pdf',
            mime_type: 'application/pdf',
            file_name: 'guide.pdf',
            file_size: 4096,
            summary: '校园办事指南 PDF 摘要',
            extracted_text: '......',
            created_at: '2026-05-30T12:00:00Z',
          },
        ],
        sources: [],
      },
    ])

    expect(messages[0].content).toBe('')
    expect(messages[0].attachments?.[0].fileName).toBe('guide.pdf')
  })

  it('正文加附件的用户消息只保留原正文', () => {
    const messages = mapConversationMessages([
      {
        message_id: 'msg-user-2',
        role: 'user',
        content: '请阅读这个附件\n附件：\n- guide.pdf：校园办事指南 PDF 摘要',
        created_at: '2026-05-30T12:01:00Z',
        attachments: [
          {
            attachment_id: 'att-2',
            kind: 'pdf',
            mime_type: 'application/pdf',
            file_name: 'guide.pdf',
            file_size: 4096,
            summary: '校园办事指南 PDF 摘要',
            extracted_text: '......',
            created_at: '2026-05-30T12:01:00Z',
          },
        ],
        sources: [],
      },
    ])

    expect(messages[0].content).toBe('请阅读这个附件')
  })
})