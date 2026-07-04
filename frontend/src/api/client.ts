// 统一的后端请求封装：拼接地址、设置 JSON 头、解析错误体。

import { getToken, getRefreshToken, login, logout, AUTH_STORAGE_KEY } from '../features/auth/authStore'

interface TokenPair { access_token: string; refresh_token: string }
let refreshPromise: Promise<TokenPair | null> | null = null

async function tryRefreshToken(baseUrl: string): Promise<TokenPair | null> {
  const currentRefreshToken = getRefreshToken()
  if (!currentRefreshToken) return null

  // Dedup concurrent refresh attempts
  if (refreshPromise) return refreshPromise

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${baseUrl}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: currentRefreshToken }),
      })
      if (!res.ok) return null
      const body = await res.json() as { access_token: string; refresh_token?: string | null }
      return {
        access_token: body.access_token,
        refresh_token: body.refresh_token ?? currentRefreshToken,
      }
    } catch {
      return null
    } finally {
      refreshPromise = null
    }
  })()

  return refreshPromise
}

function loadAuthStateForRefresh(): { user: { id: number; username: string; displayName: string; avatar: string; role: string; createdAt: string }; refreshToken: string | null } | null {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw)
      if (parsed.user) return parsed
    }
  } catch { /* ignore */ }
  return null
}

/** 认证失效时清掉 token，AuthGuard 会自动把用户踢回 /login。
 *  - 401：token 过期/无效，认证层失效，一律登出。
 *  - 403 且访问 /admin/* 接口：普通用户碰管理员接口，登出并提示无权限。
 *  其余 403（删他人帖子、账户被禁用等业务/账户层拒绝）不登出，
 *  交由调用方显示后端 detail——这些不是「会话失效」，踢人是错的。
 *  排除 /auth/login 与 /admin/login——登录接口自身的 401 是密码错，不能清。 */
function handleAuthFailure(path: string, status: number): void {
  if (getToken() === null) return
  if (path.startsWith('/auth/login') || path.startsWith('/admin/login')) return

  let reason: string | null = null
  if (status === 401) {
    reason = 'expired'
  } else if (status === 403 && path.startsWith('/admin/')) {
    reason = 'forbidden'
  }
  if (reason === null) return

  try { sessionStorage.setItem('knowcarp.auth.expiredReason', reason) } catch { /* ignore */ }
  logout()
}

/** 后端请求失败时抛出的错误，status 为 0 表示网络层失败。 */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** 向后端发起一次 JSON 请求并返回解析后的响应体。 */
export async function apiFetch<T>(
  baseUrl: string,
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = buildApiUrl(baseUrl, path)

  let response: Response
  try {
    response = await fetch(url, withRequestHeaders(init))
  } catch {
    throw new ApiError(0, '无法连接后端服务，请检查网络或设置中的后端地址。')
  }

  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/admin/login')) {
      const tokens = await tryRefreshToken(baseUrl)
      if (tokens) {
        const stored = loadAuthStateForRefresh()
        if (stored?.user) {
          login(tokens.access_token, tokens.refresh_token, stored.user)
        }
        // Retry the original request with the new token
        const retryResponse = await fetch(url, withRequestHeaders({
          ...init,
          headers: {
            ...(init?.headers as Record<string, string> ?? {}),
            Authorization: `Bearer ${tokens.access_token}`,
          },
        }))
        if (retryResponse.ok) {
          if (retryResponse.status === 204) {
            return undefined as T
          }
          return (await retryResponse.json()) as T
        }
      }
    }
    handleAuthFailure(path, response.status)
    throw new ApiError(response.status, await extractErrorDetail(response))
  }

  if (response.status === 204) {
    return undefined as T
  }

  try {
    return (await response.json()) as T
  } catch {
    throw new ApiError(response.status, '后端响应格式异常，无法解析。')
  }
}

/** 上传 multipart 表单（如音频片段）并返回解析后的 JSON 响应体。 */
export async function postForm<T>(
  baseUrl: string,
  path: string,
  form: FormData,
): Promise<T> {
  const url = buildApiUrl(baseUrl, path)

  let response: Response
  try {
    // 不手动设 Content-Type：浏览器会带上正确的 multipart boundary。
    response = await fetch(url, { method: 'POST', body: form })
  } catch {
    throw new ApiError(0, '无法连接后端服务，请检查网络或设置中的后端地址。')
  }

  if (!response.ok) {
    handleAuthFailure(path, response.status)
    throw new ApiError(response.status, await extractErrorDetail(response))
  }

  try {
    return (await response.json()) as T
  } catch {
    throw new ApiError(response.status, '后端响应格式异常，无法解析。')
  }
}

/** 发起 JSON 请求并把响应体当作二进制音频取回为 Blob（用于 TTS 播放）。 */
export async function postForAudioBlob(
  baseUrl: string,
  path: string,
  payload: unknown,
): Promise<Blob> {
  const url = buildApiUrl(baseUrl, path)

  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new ApiError(0, '无法连接后端服务，请检查网络或设置中的后端地址。')
  }

  if (!response.ok) {
    handleAuthFailure(path, response.status)
    throw new ApiError(response.status, await extractErrorDetail(response))
  }

  return response.blob()
}

export interface ServerSentEventMessage {
  event: string
  data: string
}

/** 打开一次 SSE 流式请求，并把事件按顺序回调给调用方。 */
export async function streamApiFetch(
  baseUrl: string,
  path: string,
  onEvent: (event: ServerSentEventMessage) => void | Promise<void>,
  init?: RequestInit,
): Promise<void> {
  const url = buildApiUrl(baseUrl, path)

  let response: Response
  try {
    response = await fetch(url, withRequestHeaders(init))
  } catch {
    throw new ApiError(0, '无法连接后端服务，请检查网络或设置中的后端地址。')
  }

  if (!response.ok) {
    handleAuthFailure(path, response.status)
    throw new ApiError(response.status, await extractErrorDetail(response))
  }

  if (response.body === null) {
    throw new ApiError(response.status, '后端未返回可读取的流式响应。')
  }

  await consumeEventStream(response.body, onEvent)
}

export function buildApiUrl(baseUrl: string, path: string): string {
  const base = baseUrl.trim() || "/api"
  return `${base.replace(/\/+$/, '')}${path}`
}

function withRequestHeaders(init?: RequestInit): RequestInit {
  const headers = new Headers(init?.headers ?? {})
  const isFormData =
    typeof FormData !== 'undefined' && init?.body instanceof FormData

  if (!isFormData && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  return {
    ...init,
    headers,
  }
}

async function consumeEventStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: ServerSentEventMessage) => void | Promise<void>,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done })
    buffer = buffer.replace(/\r\n/g, '\n')

    let boundaryIndex = buffer.indexOf('\n\n')
    while (boundaryIndex !== -1) {
      const rawEvent = buffer.slice(0, boundaryIndex)
      buffer = buffer.slice(boundaryIndex + 2)
      const event = parseServerSentEvent(rawEvent)
      if (event !== null) {
        await onEvent(event)
      }
      boundaryIndex = buffer.indexOf('\n\n')
    }

    if (done) {
      break
    }
  }

  const trailingEvent = parseServerSentEvent(buffer)
  if (trailingEvent !== null) {
    await onEvent(trailingEvent)
  }
}

function parseServerSentEvent(rawEvent: string): ServerSentEventMessage | null {
  if (!rawEvent.trim()) {
    return null
  }

  let eventName = 'message'
  const dataLines: string[] = []

  for (const rawLine of rawEvent.split('\n')) {
    const line = rawLine.replace(/\r$/, '')
    if (!line || line.startsWith(':')) {
      continue
    }

    const separatorIndex = line.indexOf(':')
    const field = separatorIndex === -1 ? line : line.slice(0, separatorIndex)
    const value =
      separatorIndex === -1 ? '' : line.slice(separatorIndex + 1).trimStart()

    if (field === 'event' && value) {
      eventName = value
    }
    if (field === 'data') {
      dataLines.push(value)
    }
  }

  if (dataLines.length === 0) {
    return null
  }

  return {
    event: eventName,
    data: dataLines.join('\n'),
  }
}

/** 从 FastAPI 默认错误体 { detail } 中提取可读信息。 */
async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string' && body.detail.trim()) {
      return body.detail
    }
  } catch {
    // 错误体不是 JSON 时回退到通用提示。
  }
  return `请求失败（HTTP ${response.status}）`
}
