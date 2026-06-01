// 消息通知相关类型定义。

/** 通知类型：like=赞, collect=收藏, comment=评论, system=系统通知 */
export type NotificationType = 'like' | 'collect' | 'comment' | 'system'

/** 消息中心类型筛选 tab */
export type NotificationTab = NotificationType | 'all'
