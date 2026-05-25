// 统一的后端请求封装：拼接地址、设置 JSON 头、解析错误体。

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
  const url = `${baseUrl.replace(/\/+$/, '')}${path}`

  let response: Response
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(init?.headers ?? {}),
      },
    })
  } catch {
    throw new ApiError(0, '无法连接后端服务，请检查网络或设置中的后端地址。')
  }

  if (!response.ok) {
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
