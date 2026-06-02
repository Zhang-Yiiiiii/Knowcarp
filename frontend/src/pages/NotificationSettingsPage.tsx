// 通知设置页面：左侧导航（账号与密码 / 消息）+ 中间内容 + 右侧常见问题。
// 三列独立卡片布局。
// 当通知开关从关闭变为开启时，自动将该类型的历史未读消息标记为已读，
// 避免开关开启后出现大量旧的未读小红点。

import { useLocation, useNavigate } from 'react-router-dom'
import { useSettings } from '../features/settings/useSettings'
import { markAllRead } from '../features/notifications/notificationStore'

/** 通知设置 key 到后端通知类型的映射。 */
const SETTING_TO_NOTIF_TYPE: Record<string, string> = {
  notifyLikeEnabled: 'like',
  notifyCollectEnabled: 'collect',
  notifyCommentEnabled: 'comment',
}

type SettingsTab = 'account' | 'notif'

export function NotificationSettingsPage() {
  const { settings, updateSettings } = useSettings()
  const location = useLocation()
  const navigate = useNavigate()
  const activeTab: SettingsTab = location.pathname === '/settings/account' ? 'account' : 'notif'

  /** 切换通知开关，从关闭变为开启时标记该类通知全部已读。 */
  function handleToggle(key: 'notifyLikeEnabled' | 'notifyCollectEnabled' | 'notifyCommentEnabled') {
    const wasEnabled = settings[key]
    updateSettings({ [key]: !wasEnabled })
    if (!wasEnabled) {
      // 从关闭变为开启：将该类型的历史未读通知全部标记为已读
      const notifType = SETTING_TO_NOTIF_TYPE[key]
      markAllRead(settings.apiBaseUrl, notifType)
    }
  }

  return (
    <section className="page" aria-label="通知设置">
      <div className="settings-layout">
        {/* 左侧设置卡片（导航 + 内容，中间竖线分隔） */}
        <div className="settings-card settings-main">
          <nav className="settings-sidebar">
            <button
              className={`settings-nav-item${activeTab === 'account' ? ' settings-nav-item--active' : ''}`}
              type="button"
              onClick={() => navigate('/settings/account')}
            >
              账号与密码
            </button>
            <button
              className={`settings-nav-item${activeTab === 'notif' ? ' settings-nav-item--active' : ''}`}
              type="button"
              onClick={() => navigate('/settings/notification')}
            >
              消息
            </button>
          </nav>

          <div className="settings-content">
            {activeTab === 'notif' ? (
              <>
                <div className="settings-content-header">
                  <h2>消息通知</h2>
                  <p>管理你收到的消息通知类型</p>
                </div>
                <div className="settings-section">
                  <p>选择你希望接收的通知类型。关闭后新产生的该类互动将不再推送提醒。</p>

                  <div className="settings-row">
                    <div>
                      <div className="settings-row-label">点赞通知</div>
                      <div className="settings-row-desc">当有人赞了你的帖子时通知你</div>
                    </div>
                    <button
                      className="switch"
                      role="switch"
                      aria-checked={settings.notifyLikeEnabled}
                      data-checked={settings.notifyLikeEnabled}
                      aria-label="点赞通知开关"
                      onClick={() => handleToggle('notifyLikeEnabled')}
                    >
                      <span className="switch-knob" />
                    </button>
                  </div>

                  <div className="settings-row">
                    <div>
                      <div className="settings-row-label">收藏通知</div>
                      <div className="settings-row-desc">当有人收藏了你的帖子时通知你</div>
                    </div>
                    <button
                      className="switch"
                      role="switch"
                      aria-checked={settings.notifyCollectEnabled}
                      data-checked={settings.notifyCollectEnabled}
                      aria-label="收藏通知开关"
                      onClick={() => handleToggle('notifyCollectEnabled')}
                    >
                      <span className="switch-knob" />
                    </button>
                  </div>

                  <div className="settings-row">
                    <div>
                      <div className="settings-row-label">评论通知</div>
                      <div className="settings-row-desc">当有人评论了你的帖子或回复了你的评论时通知你</div>
                    </div>
                    <button
                      className="switch"
                      role="switch"
                      aria-checked={settings.notifyCommentEnabled}
                      data-checked={settings.notifyCommentEnabled}
                      aria-label="评论通知开关"
                      onClick={() => handleToggle('notifyCommentEnabled')}
                    >
                      <span className="switch-knob" />
                    </button>
                  </div>

                  <p className="settings-system-hint">系统通知（如审核结果、精选通知）无法关闭。</p>
                </div>
              </>
            ) : (
              <>
                <div className="settings-content-header">
                  <h2>账号与密码</h2>
                  <p>管理你的登录凭证和账户安全</p>
                </div>
                <p className="settings-placeholder">账号与密码设置将在后续版本中上线。</p>
              </>
            )}
          </div>
        </div>

        {/* 右侧常见问题卡片 */}
        <aside className="settings-card settings-faq">
          <h3 className="settings-faq-title">常见问题</h3>
          <div className="settings-faq-list">
            <span className="settings-faq-item">我忘记了登录密码，应该怎么重置？</span>
            <span className="settings-faq-item">如何关闭特定类型的消息推送通知？</span>
            <span className="settings-faq-item">我的消息通知内容会被其他用户看到吗？</span>
            <span className="settings-faq-item">已经开启了通知权限，为什么还是收不到？</span>
            <span className="settings-faq-item">如何开启双重验证来提升账号安全性？</span>
          </div>
        </aside>
      </div>
    </section>
  )
}
