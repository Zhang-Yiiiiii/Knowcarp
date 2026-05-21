import { describe, expect, it } from 'vitest'
import { generateId } from './id'

describe('generateId', () => {
  it('多次调用生成不同的 ID', () => {
    expect(generateId()).not.toBe(generateId())
  })

  it('带前缀时以前缀开头', () => {
    expect(generateId('msg-user')).toMatch(/^msg-user-/)
  })
})
