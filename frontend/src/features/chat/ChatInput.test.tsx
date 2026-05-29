import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ChatInput } from './ChatInput'

afterEach(() => {
  vi.restoreAllMocks()
})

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

  it('支持把文件直接拖拽到输入框中', () => {
    const onSend = vi.fn()
    const { container } = render(
      <ChatInput disabled={false} onSend={onSend} />,
    )

    const form = container.querySelector<HTMLFormElement>('form.chat-input')
    if (!form) {
      throw new Error('未找到聊天输入框表单。')
    }

    const file = new File(['drop'], '拖拽说明.txt', {
      type: 'text/plain',
    })

    fireEvent.dragEnter(form, {
      dataTransfer: { files: [file], types: ['Files'] },
    })
    expect(form).toHaveAttribute('data-drop-active', 'true')

    fireEvent.drop(form, {
      dataTransfer: { files: [file], types: ['Files'] },
    })

    expect(form).toHaveAttribute('data-drop-active', 'false')
    expect(screen.getByText('拖拽说明.txt')).toBeInTheDocument()
  })

  it('输入框会在三行以内增高，超过三行后改为滚动', () => {
    const getComputedStyleSpy = vi
      .spyOn(window, 'getComputedStyle')
      .mockReturnValue({
        lineHeight: '24px',
        paddingTop: '0px',
        paddingBottom: '0px',
      } as CSSStyleDeclaration)

    const onSend = vi.fn()
    render(<ChatInput disabled={false} onSend={onSend} />)

    const textarea = screen.getByLabelText('消息输入框') as HTMLTextAreaElement
    let mockedScrollHeight = 20
    Object.defineProperty(textarea, 'scrollHeight', {
      configurable: true,
      get: () => mockedScrollHeight,
    })

    fireEvent.change(textarea, { target: { value: '一行文字' } })
    expect(textarea.style.height).toBe('24px')
    expect(textarea.style.overflowY).toBe('hidden')

    mockedScrollHeight = 120
    fireEvent.change(textarea, { target: { value: '1\n2\n3\n4' } })
    expect(textarea.style.height).toBe('72px')
    expect(textarea.style.overflowY).toBe('auto')

    getComputedStyleSpy.mockRestore()
  })
})