import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import { MarkdownContent } from './MarkdownContent'

// assistant 回复来自 LLM，属于不可信内容，必须当成攻击面校验。
describe('MarkdownContent XSS 防护', () => {
  it('正常 Markdown 渲染为对应 HTML', () => {
    const { container } = render(
      <MarkdownContent content={'## 借阅区\n- 开放到 22:00。'} />,
    )

    expect(container.querySelector('h2')?.textContent).toBe('借阅区')
    expect(container.querySelector('li')?.textContent).toContain('开放到 22:00。')
  })

  it('原始 HTML 标签不会被解析为真实元素', () => {
    const { container } = render(
      <MarkdownContent
        content={'<script>window.__pwned = true</script><iframe src="evil"></iframe>'}
      />,
    )

    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('iframe')).toBeNull()
  })

  it('img 标签写法不会注入带 onerror 的真实图片', () => {
    const { container } = render(
      <MarkdownContent content={'<img src=x onerror="window.__pwned=true">'} />,
    )

    const img = container.querySelector('img')
    // react-markdown 默认不解析原始 HTML；即便解析也绝不能带 onerror。
    expect(img?.getAttribute('onerror') ?? null).toBeNull()
  })

  it('javascript: 协议链接的 href 被中和', () => {
    const { container } = render(
      <MarkdownContent content={'[点我](javascript:alert(1))'} />,
    )

    const anchor = container.querySelector('a')
    expect(anchor).not.toBeNull()
    const href = anchor?.getAttribute('href') ?? ''
    expect(href.toLowerCase()).not.toContain('javascript:')
  })

  it('data: 协议链接的 href 被中和', () => {
    const { container } = render(
      <MarkdownContent
        content={'[x](data:text/html,<script>alert(1)</script>)'}
      />,
    )

    const href = container.querySelector('a')?.getAttribute('href') ?? ''
    expect(href.toLowerCase()).not.toContain('data:')
  })

  it('正常的 https 链接保留，并带 rel/target 安全属性', () => {
    const { container } = render(
      <MarkdownContent content={'[官网](https://www.scut.edu.cn)'} />,
    )

    const anchor = container.querySelector('a')
    expect(anchor?.getAttribute('href')).toBe('https://www.scut.edu.cn')
    expect(anchor?.getAttribute('rel')).toContain('noreferrer')
    expect(anchor?.getAttribute('target')).toBe('_blank')
  })
})
