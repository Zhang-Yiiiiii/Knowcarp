import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  AUTH_STORAGE_KEY,
  User,
  getRefreshToken,
  getToken,
  login,
  logout,
  resetAuthStore,
  updateUser,
} from './authStore'

const user: User = {
  id: 1,
  username: 'test_user',
  displayName: 'Test User',
  avatar: '',
  role: 'user',
  createdAt: '2026-01-01',
}

beforeEach(() => {
  localStorage.clear()
  resetAuthStore()
})

afterEach(() => {
  resetAuthStore()
})

describe('AUTH_STORAGE_KEY', () => {
  it('is exported as a string constant', () => {
    expect(typeof AUTH_STORAGE_KEY).toBe('string')
    expect(AUTH_STORAGE_KEY.length).toBeGreaterThan(0)
  })
})

describe('login()', () => {
  it('stores token, refreshToken, and user', () => {
    login('at', 'rt', user)
    expect(getToken()).toBe('at')
    expect(getRefreshToken()).toBe('rt')

    const raw = localStorage.getItem(AUTH_STORAGE_KEY)
    expect(raw).not.toBeNull()
    const parsed = JSON.parse(raw!)
    expect(parsed.token).toBe('at')
    expect(parsed.refreshToken).toBe('rt')
    expect(parsed.user.username).toBe('test_user')
  })
})

describe('logout()', () => {
  it('clears token, refreshToken, and user', () => {
    login('at', 'rt', user)
    logout()
    expect(getToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('persists null state to localStorage', () => {
    login('at', 'rt', user)
    logout()
    const raw = localStorage.getItem(AUTH_STORAGE_KEY)
    const parsed = JSON.parse(raw!)
    expect(parsed.token).toBeNull()
    expect(parsed.refreshToken).toBeNull()
    expect(parsed.user).toBeNull()
  })
})

describe('getRefreshToken()', () => {
  it('returns null when no user is logged in', () => {
    expect(getRefreshToken()).toBeNull()
  })

  it('returns the stored refresh token when logged in', () => {
    login('at', 'rt_abc', user)
    expect(getRefreshToken()).toBe('rt_abc')
  })
})

describe('updateUser() preserves refreshToken', () => {
  it('keeps refreshToken when updating user profile', () => {
    login('at', 'rt_keep', user)
    updateUser({ displayName: 'New Name' })
    expect(getRefreshToken()).toBe('rt_keep')
    expect(getToken()).toBe('at')
  })
})

describe('backward compatibility — missing refreshToken in storage', () => {
  it('returns null for getRefreshToken when storage lacks the field', () => {
    // Simulate old localStorage format without refreshToken
    const oldState = { token: 'old_tok', user }
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(oldState))
    resetAuthStore() // force re-read from localStorage
    expect(getToken()).toBe('old_tok')
    expect(getRefreshToken()).toBeNull()
  })
})
