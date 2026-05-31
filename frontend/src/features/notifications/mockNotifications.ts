// 通知 Mock 数据生成器。
// 提供 25 条覆盖多种类型/时间的示例通知，供 UI 预览使用。

import type { Notification } from './types'

/** 生成一份固定通知列表（25 条），时间相对当前时刻偏移。 */
export function generateMockNotifications(): Notification[] {
  const now = Date.now()

  const mins = (m: number) => new Date(now - m * 60 * 1000).toISOString()
  const hours = (h: number) => new Date(now - h * 3600 * 1000).toISOString()
  const days = (d: number) => new Date(now - d * 86400 * 1000).toISOString()

  return [
    {
      id: 'n1', type: 'like', title: '张三 赞了你的帖子',
      content: '"图书馆借阅区开放时间变了？"',
      isRead: false, created_at: mins(3), source_post_id: 'p1', source_user_name: '张三',
    },
    {
      id: 'n2', type: 'collect', title: '李四 收藏了你的帖子',
      content: '"宿舍报修流程详解"',
      isRead: false, created_at: mins(15), source_post_id: 'p2', source_user_name: '李四',
    },
    {
      id: 'n3', type: 'comment', title: '王五 评论了你的帖子',
      content: '"请问热水供应到几点？谢谢！"',
      isRead: false, created_at: mins(28), source_post_id: 'p3', source_user_name: '王五',
    },
    {
      id: 'n4', type: 'like', title: '小明 赞了你的帖子',
      content: '"食堂周末开放时间"',
      isRead: true, created_at: mins(55), source_post_id: 'p4', source_user_name: '小明',
    },
    {
      id: 'n5', type: 'comment', title: '小红 回复了你的评论',
      content: '"同意，希望学校能延长图书馆自习室到晚上11点"',
      isRead: false, created_at: mins(90), source_post_id: 'p5', source_user_name: '小红',
    },
    {
      id: 'n6', type: 'like', title: '校园观察员 赞了你的帖子',
      content: '"北门快递站取件攻略"',
      isRead: true, created_at: hours(2), source_post_id: 'p6', source_user_name: '校园观察员',
    },
    {
      id: 'n7', type: 'collect', title: '生活委员 收藏了你的帖子',
      content: '"校园卡充值的3种方式对比"',
      isRead: true, created_at: hours(3), source_post_id: 'p7', source_user_name: '生活委员',
    },
    {
      id: 'n8', type: 'system', title: '你的帖子入选精选',
      content: '"图书馆借阅区开放时间"已被管理员标记为精选内容',
      isRead: false, created_at: hours(5), source_post_id: 'p1',
    },
    {
      id: 'n9', type: 'like', title: '辅导员老王 赞了你的帖子',
      content: '"奖学金申请经验分享"',
      isRead: true, created_at: hours(7), source_post_id: 'p8', source_user_name: '辅导员老王',
    },
    {
      id: 'n10', type: 'comment', title: '学习搭子 评论了你的帖子',
      content: '"同问，希望下学期能增加更多选修课名额"',
      isRead: true, created_at: hours(9), source_post_id: 'p9', source_user_name: '学习搭子',
    },
    {
      id: 'n11', type: 'system', title: '欢迎加入博学小鲤',
      content: '你的校园问答之旅正式开始！可以发布帖子、回答问题，和同学们一起共建校园知识库。',
      isRead: true, created_at: hours(24),
    },
    {
      id: 'n12', type: 'like', title: '办事向导 赞了你的帖子',
      content: '"毕业手续办理清单"',
      isRead: true, created_at: days(1), source_post_id: 'p10', source_user_name: '办事向导',
    },
    {
      id: 'n13', type: 'collect', title: '宿舍互助员 收藏了你的帖子',
      content: '"校外租房注意事项总结"',
      isRead: true, created_at: days(1), source_post_id: 'p11', source_user_name: '宿舍互助员',
    },
    {
      id: 'n14', type: 'comment', title: '图书馆向导 评论了你的帖子',
      content: '"三楼自习室上周末已经延长到10点半啦"',
      isRead: true, created_at: days(2), source_post_id: 'p1', source_user_name: '图书馆向导',
    },
    {
      id: 'n15', type: 'system', title: '管理员审核通过了你的帖子',
      content: '你的帖子《校园网使用指南》已通过审核，现已公开展示。',
      isRead: true, created_at: days(2), source_post_id: 'p12',
    },
    {
      id: 'n16', type: 'collect', title: '校园跑腿通 收藏了你的帖子',
      content: '"校园周边美食推荐"',
      isRead: true, created_at: days(2), source_post_id: 'p13', source_user_name: '校园跑腿通',
    },
    {
      id: 'n17', type: 'like', title: '学习搭子 赞了你的帖子',
      content: '"期末复习资料去哪找"',
      isRead: true, created_at: days(2), source_post_id: 'p14', source_user_name: '学习搭子',
    },
    {
      id: 'n18', type: 'comment', title: '小明 回复了你的评论',
      content: '"好的谢谢！我明天就去试试"',
      isRead: true, created_at: days(3), source_post_id: 'p5', source_user_name: '小明',
    },
    {
      id: 'n19', type: 'system', title: '系统维护通知',
      content: '博学小鲤将于本周六凌晨2:00-4:00进行系统维护，期间部分功能可能不可用。',
      isRead: true, created_at: days(3),
    },
    {
      id: 'n20', type: 'like', title: '生活委员 赞了你的帖子',
      content: '"校园二手交易平台推荐"',
      isRead: true, created_at: days(3), source_post_id: 'p15', source_user_name: '生活委员',
    },
    {
      id: 'n21', type: 'collect', title: '校园观察员 收藏了你的帖子',
      content: '"期末考试复习攻略"',
      isRead: false, created_at: mins(42), source_post_id: 'p16', source_user_name: '校园观察员',
    },
    {
      id: 'n22', type: 'comment', title: '办事向导 评论了你的帖子',
      content: '"补充一下，北门快递站晚上8点后就关了"',
      isRead: false, created_at: mins(8), source_post_id: 'p6', source_user_name: '办事向导',
    },
    {
      id: 'n23', type: 'like', title: '图书馆向导 赞了你的帖子',
      content: '"校园自习室大全"',
      isRead: false, created_at: mins(12), source_post_id: 'p17', source_user_name: '图书馆向导',
    },
    {
      id: 'n24', type: 'collect', title: '辅导员老王 收藏了你的帖子',
      content: '"选课避坑指南"',
      isRead: true, created_at: hours(12), source_post_id: 'p18', source_user_name: '辅导员老王',
    },
    {
      id: 'n25', type: 'comment', title: '宿舍互助员 回复了你的评论',
      content: '"不用担心，报修后一般半天内就有人来修的"',
      isRead: false, created_at: hours(1), source_post_id: 'p2', source_user_name: '宿舍互助员',
    },
  ]
}
