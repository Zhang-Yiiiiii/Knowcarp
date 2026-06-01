// 帖子前端视图模型：隔离后端 snake_case 字段和页面交互状态。

export interface PostViewModel {
  postId: string
  title: string
  board: string
  content: string
  authorName: string
  likeCount: number
  commentCount: number
  collectCount: number
  likedByMe: boolean
  collectedByMe: boolean
  commentsExpanded?: boolean
}
