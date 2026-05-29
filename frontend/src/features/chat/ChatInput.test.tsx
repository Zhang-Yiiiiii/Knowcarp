import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ChatInput } from './ChatInput'

describe('ChatInput', () => {
  it('添加附件后会显示卡片并支持移除', async () => {
    const user = userEvent.setup()
    const onSend = vi.fn()
    const { container } = render(
      <ChatInput disabled={false} onSend={onSend} />,
    )

    const fileInput = container.querySelector<HTMLInputElement>('input[type="file"]')
    if (!fileInput) {
      throw new Error('未找到附件输入框。')
    }

    const file = new File(['guide'], '项目清单.pdf', {
      type: 'application/pdf',
    })
    await user.upload(fileInput, file)

    expect(screen.getByText('项目清单.pdf')).toBeInTheDocument()

    await user.click(
      screen.getByRole('button', { name: '移除附件 项目清单.pdf' }),
    )

    expect(screen.queryByText('项目清单.pdf')).not.toBeInTheDocument()
  })

  it('输入文本并发送时保留现有 onSend 协议', async () => {
    const user = userEvent.setup()
    const onSend = vi.fn()
    render(<ChatInput disabled={false} onSend={onSend} />)

    await user.type(screen.getByLabelText('消息输入框'), '这样')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(onSend).toHaveBeenCalledWith('这样', [])
  })
})