import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from './client'
import { getToken, login, resetAuthStore } from '../features/auth/authStore'

const REASON_KEY = 'knowcarp.auth.expiredReason'

function failingFetch(status: number) {
  return vi.fn().mockResolvedValue({
    ok: false,
    status,
    json: async () => ({ detail: 'boom' }),
  })
}

function loginAsUser() {
  login('tok', 'refresh_tok', {
    id: 1,
    username: 'stu',
    displayName: '学生',
    avatar: '',
    role: 'user',
    createdAt: '2026-01-01',
  })
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  loginAsUser()
})

afterEach(() => {
  vi.unstubAllGlobals()
  resetAuthStore()
})

describe('apiFetch 认证失效兜底', () => {
  it('401 → 登出并写 expired 原因', async () => {
    vi.stubGlobal('fetch', failingFetch(401))
    await expect(apiFetch('http://api.test', '/posts/feed')).rejects.toThrow()
    expect(getToken()).toBeNull()
    expect(sessionStorage.getItem(REASON_KEY)).toBe('expired')
  })

  it('403 访问 /admin/* → 登出并写 forbidden 原因', async () => {
    vi.stubGlobal('fetch', failingFetch(403))
    await expect(apiFetch('http://api.test', '/admin/users')).rejects.toThrow()
    expect(getToken()).toBeNull()
    expect(sessionStorage.getItem(REASON_KEY)).toBe('forbidden')
  })

  it('403 业务接口（删他人帖子）→ 不登出，不写原因', async () => {
    vi.stubGlobal('fetch', failingFetch(403))
    await expect(apiFetch('http://api.test', '/posts/abc')).rejects.toThrow()
    expect(getToken()).toBe('tok')
    expect(sessionStorage.getItem(REASON_KEY)).toBeNull()
  })

  it('401 来自登录端点自身 → 不登出（密码错不误踢）', async () => {
    vi.stubGlobal('fetch', failingFetch(401))
    await expect(apiFetch('http://api.test', '/auth/login')).rejects.toThrow()
    expect(getToken()).toBe('tok')
    expect(sessionStorage.getItem(REASON_KEY)).toBeNull()
  })
})
