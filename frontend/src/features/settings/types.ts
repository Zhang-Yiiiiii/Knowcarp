// 设置板块的数据结构。

export type ThemeMode = 'light' | 'dark'

/** 持久化在浏览器本地的应用设置。 */
export interface AppSettings {
  /** Knowcarp 后端服务地址。 */
  apiBaseUrl: string
  /** 当前浏览器的用户标识，用于后端日志与会话归属（一期无登录）。 */
  userId: string
  /** 界面主题。 */
  theme: ThemeMode
}
