import ReactMarkdown from 'react-markdown'
import type { Options as ReactMarkdownOptions } from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface MarkdownContentProps {
  content: string
}

/** 仅允许的安全 URL 协议；assistant 回复来自 LLM，属于不可信内容。 */
const SAFE_URL_PATTERN = /^(https?:|mailto:|tel:)/i

/**
 * 在 react-markdown 默认 urlTransform 之上再做一层显式协议校验，
 * 拦截 javascript:、vbscript:、data: 等可执行/可注入协议。
 * 相对链接与锚点（不含协议）放行。
 */
function sanitizeUrl(url: string): string {
  const trimmed = url.trim()
  // 含协议分隔符但不在白名单内的一律清空，避免 javascript:alert(1) 之类注入。
  if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed) && !SAFE_URL_PATTERN.test(trimmed)) {
    return ''
  }
  return url
}

const MARKDOWN_COMPONENTS: ReactMarkdownOptions['components'] = {
  a: ({ href, ...props }) => (
    <a
      {...props}
      href={href ? sanitizeUrl(href) : undefined}
      rel="noreferrer"
      target="_blank"
    />
  ),
}

export function MarkdownContent({ content }: MarkdownContentProps) {
  return (
    <div className="chat-markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={sanitizeUrl}
        components={MARKDOWN_COMPONENTS}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}