// 消息通知相关类型定义。

/** 通知类型：like=赞, collect=收藏, comment=评论, system=系统通知 */
export type NotificationType = 'like' | 'collect' | 'comment' | 'system'

/** 单条通知 */
export interface Notification {
  /** 通知唯一标识 */
  id: string
  /** 通知类型 */
  type: NotificationType
  /** 标题（如"张三 赞了你的帖子"） */
  title: string
  /** 正文摘要 */
  content: string
  /** 是否已读 */
  isRead: boolean
  /** 创建时间（ISO 8601） */
  created_at: string
  /** 关联帖子 ID（可跳转至 /posts?highlightId=<id>） */
  source_post_id?: string
  /** 触发用户名称 */
  source_user_name?: string
}

/** 消息中心类型筛选 tab */
export type NotificationTab = NotificationType | 'all'
