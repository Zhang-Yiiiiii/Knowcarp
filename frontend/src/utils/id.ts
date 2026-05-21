// 生成带可选前缀的唯一 ID，用于消息 ID、用户 ID 等。
export function generateId(prefix?: string): string {
  const random =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : Math.random().toString(36).slice(2) + Date.now().toString(36)
  return prefix ? `${prefix}-${random}` : random
}
