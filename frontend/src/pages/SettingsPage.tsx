// 设置板块：后端地址、主题、用户标识等本地配置（一期无登录）。

import { useState } from 'react'
import { fetchHealth } from '../api/chatApi'
import { ApiError } from '../api/client'
import { CheckIcon } from '../components/icons'
import { normalizeApiBaseUrl } from '../features/settings/settingsStore'
import { useSettings } from '../features/settings/useSettings'
import { ACCENT_THEMES } from '../features/settings/types'
import { markAllRead } from '../features/notifications/notificationStore'

type ConnectionState = 'idle' | 'testing' | 'ok' | 'fail'

export function SettingsPage() {
  const { settings, updateSettings } = useSettings()
  const [draftBaseUrl, setDraftBaseUrl] = useState(settings.apiBaseUrl)
  const [syncedBaseUrl, setSyncedBaseUrl] = useState(settings.apiBaseUrl)
  const [connection, setConnection] = useState<ConnectionState>('idle')
  const [connectionMessage, setConnectionMessage] = useState('')

  // 渲染期调整 state：当已保存的后端地址变化时（如保存成功后），同步草稿输入框。
  if (settings.apiBaseUrl !== syncedBaseUrl) {
    setSyncedBaseUrl(settings.apiBaseUrl)
    setDraftBaseUrl(settings.apiBaseUrl)
  }

  const trimmedDraft = draftBaseUrl.trim()
  const normalizedDraft = normalizeApiBaseUrl(trimmedDraft)
  const canSave =
    trimmedDraft !== '' && (normalizedDraft === null || normalizedDraft !== settings.apiBaseUrl)

  const saveBaseUrl = () => {
    if (normalizedDraft === null) {
      setConnection('fail')
      setConnectionMessage('请输入后端服务地址，不要使用前端页面地址。')
      return
    }
    updateSettings({ apiBaseUrl: normalizedDraft })
    setConnection('idle')
    setConnectionMessage('')
  }

  /** 通知设置 key 到后端通知类型的映射。 */
  const SETTING_TO_NOTIF_TYPE: Record<string, string> = {
    notifyLikeEnabled: 'like',
    notifyCollectEnabled: 'collect',
    notifyCommentEnabled: 'comment',
  }

  /** 切换通知开关，从关闭变为开启时标记该类通知全部已读。 */
  function handleToggle(
    key: 'notifyLikeEnabled' | 'notifyCollectEnabled' | 'notifyCommentEnabled',
  ) {
    const wasEnabled = settings[key]
    updateSettings({ [key]: !wasEnabled })
    if (!wasEnabled) {
      const notifType = SETTING_TO_NOTIF_TYPE[key]
      markAllRead(settings.apiBaseUrl, notifType)
    }
  }

  const testConnection = async () => {
    if (!trimmedDraft) {
      return
    }
    setConnection('testing')
    setConnectionMessage('')
    try {
      if (normalizedDraft === null) {
        throw new ApiError(0, '请输入后端服务地址，不要使用前端页面地址。')
      }
      const health = await fetchHealth(normalizedDraft)
      setConnection('ok')
      setConnectionMessage(`连接正常（${health.status} / ${health.environment}）`)
    } catch (err) {
      setConnection('fail')
      setConnectionMessage(
        err instanceof ApiError ? err.message : '连接失败，请检查后端地址。',
      )
    }
  }

  return (
    <section className="page settings-page" aria-label="设置">
      <header className="page-header">
        <div>
          <h1 className="page-title">设置</h1>
          <p className="page-subtitle">本地偏好与后端连接</p>
        </div>
      </header>

      <div className="settings-card">
        <h2 className="settings-section-title">后端连接</h2>
        <label className="settings-field">
          <span className="settings-label">后端服务地址</span>
          <input
            className="settings-input"
            type="text"
            aria-label="后端服务地址"
            value={draftBaseUrl}
            onChange={(event) => setDraftBaseUrl(event.target.value)}
          />
        </label>
        <div className="settings-actions">
          <button
            className="primary-button"
            type="button"
            onClick={saveBaseUrl}
            disabled={!canSave}
          >
            保存地址
          </button>
          <button
            className="ghost-button"
            type="button"
            onClick={testConnection}
            disabled={connection === 'testing' || !trimmedDraft}
          >
            {connection === 'testing' ? '测试中…' : '测试连接'}
          </button>
        </div>
        {connectionMessage && (
          <p
            className={`settings-hint settings-hint--${connection}`}
            role={connection === 'fail' ? 'alert' : 'status'}
          >
            {connectionMessage}
          </p>
        )}
      </div>

      <div className="settings-card">
        <h2 className="settings-section-title">聊天</h2>

        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <div>
            <span className="settings-label">聊天流式输出</span>
            <p className="settings-hint">
              开启后聊天回答会按后端 SSE 事件逐步显示，可随时关闭回退到同步模式。
            </p>
          </div>
          <button
            className="switch"
            type="button"
            role="switch"
            aria-label="聊天流式输出"
            aria-checked={settings.chatStreamEnabled}
            data-checked={settings.chatStreamEnabled}
            onClick={() =>
              updateSettings({
                chatStreamEnabled: !settings.chatStreamEnabled,
              })
            }
          >
            <span className="switch-knob" />
          </button>
        </div>
      </div>

      <div className="settings-card">
        <h2 className="settings-section-title">语音</h2>

        <p className="settings-hint">
          输入（转文字）与输出（朗读）可分别选择，自由组合。本地走浏览器原生引擎，零配置
          （识别实际走浏览器厂商云）；离线走后端本机模型（whisper.cpp 转写 / piper 朗读），
          断网可用，需先下载模型（见 scripts/setup_voice.py）；API 走后端代理的云端服务，
          音质最好，需在后端 .env 配置 VOICE_* 凭据。
        </p>

        <div className="settings-field">
          <span className="settings-label">语音输入（转文字）</span>
          <div className="segmented" role="group" aria-label="语音输入方案">
            {(
              [
                { id: 'local', label: '本地（浏览器）' },
                { id: 'offline', label: '离线（本机模型）' },
                { id: 'api', label: 'API（云端）' },
              ] as const
            ).map((option) => (
              <button
                key={option.id}
                type="button"
                className="segmented-item"
                aria-pressed={settings.voiceSttProvider === option.id}
                data-active={settings.voiceSttProvider === option.id}
                onClick={() => updateSettings({ voiceSttProvider: option.id })}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <div className="settings-field">
          <span className="settings-label">语音输出（朗读）</span>
          <div className="segmented" role="group" aria-label="语音输出方案">
            {(
              [
                { id: 'local', label: '本地（浏览器）' },
                { id: 'offline', label: '离线（本机模型）' },
                { id: 'api', label: 'API（云端）' },
              ] as const
            ).map((option) => (
              <button
                key={option.id}
                type="button"
                className="segmented-item"
                aria-pressed={settings.voiceTtsProvider === option.id}
                data-active={settings.voiceTtsProvider === option.id}
                onClick={() => updateSettings({ voiceTtsProvider: option.id })}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <div>
            <span className="settings-label">自动朗读回答</span>
            <p className="settings-hint">
              开启后每条新回答完成会自动朗读（也可在聊天页右上角喇叭切换）。
            </p>
          </div>
          <button
            className="switch"
            type="button"
            role="switch"
            aria-label="自动朗读回答"
            aria-checked={settings.voiceAutoSpeak}
            data-checked={settings.voiceAutoSpeak}
            onClick={() =>
              updateSettings({ voiceAutoSpeak: !settings.voiceAutoSpeak })
            }
          >
            <span className="switch-knob" />
          </button>
        </div>
      </div>

      <div className="settings-card">
        <h2 className="settings-section-title">外观</h2>

        <div className="settings-field">
          <span className="settings-label">主题色</span>
          <div className="theme-picker">
            {ACCENT_THEMES.map((theme) => {
              const active = settings.accent === theme.id
              return (
                <button
                  key={theme.id}
                  type="button"
                  className="theme-swatch-wrap"
                  aria-label={theme.label}
                  aria-pressed={active}
                  data-active={active}
                  onClick={() => updateSettings({ accent: theme.id })}
                >
                  <span
                    className="theme-swatch"
                    style={{ background: theme.swatch }}
                  >
                    {active && <CheckIcon width={16} height={16} />}
                  </span>
                  <span className="theme-swatch-label">{theme.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <span className="settings-label">深色模式</span>
          <button
            className="switch"
            type="button"
            role="switch"
            aria-label="深色模式"
            aria-checked={settings.theme === 'dark'}
            data-checked={settings.theme === 'dark'}
            onClick={() =>
              updateSettings({
                theme: settings.theme === 'dark' ? 'light' : 'dark',
              })
            }
          >
            <span className="switch-knob" />
          </button>
        </div>
      </div>

      <div className="settings-card">
        <h2 className="settings-section-title">通知</h2>

        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <div>
            <span className="settings-label">点赞通知</span>
          </div>
          <button
            className="switch"
            type="button"
            role="switch"
            aria-label="点赞通知"
            aria-checked={settings.notifyLikeEnabled}
            data-checked={settings.notifyLikeEnabled}
            onClick={() => handleToggle('notifyLikeEnabled')}
          >
            <span className="switch-knob" />
          </button>
        </div>

        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <div>
            <span className="settings-label">收藏通知</span>
          </div>
          <button
            className="switch"
            type="button"
            role="switch"
            aria-label="收藏通知"
            aria-checked={settings.notifyCollectEnabled}
            data-checked={settings.notifyCollectEnabled}
            onClick={() => handleToggle('notifyCollectEnabled')}
          >
            <span className="switch-knob" />
          </button>
        </div>

        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <div>
            <span className="settings-label">评论通知</span>
          </div>
          <button
            className="switch"
            type="button"
            role="switch"
            aria-label="评论通知"
            aria-checked={settings.notifyCommentEnabled}
            data-checked={settings.notifyCommentEnabled}
            onClick={() => handleToggle('notifyCommentEnabled')}
          >
            <span className="switch-knob" />
          </button>
        </div>
      </div>

      <div className="settings-card">
        <h2 className="settings-section-title">账户</h2>
        <div className="settings-field settings-field--row" style={{ paddingBlock: 7 }}>
          <span className="settings-label">用户标识</span>
          <code className="settings-value">{settings.userId}</code>
        </div>
        <p className="settings-hint">
          用户标识由浏览器本地生成，用于后端会话归属。登录后使用账户 ID。
        </p>
      </div>
    </section>
  )
}
