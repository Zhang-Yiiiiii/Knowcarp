// 剪贴板封装：便于帖子分享逻辑在浏览器和测试中复用。

/** 复制文本到系统剪贴板。 */
export function copyTextToClipboard(text: string): Promise<void> {
  return navigator.clipboard.writeText(text)
}
