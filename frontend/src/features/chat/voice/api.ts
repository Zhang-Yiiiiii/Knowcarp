// 经后端代理的语音转写 / 合成调用，供「云端 API」与「离线后端」两条链路复用
// （只是端点不同）。「本地浏览器方案」不走这里，直接用 Web Speech API（见两个 hook）。

import { postForAudioBlob, postForm } from '../../../api/client'
import type { VoiceProvider } from '../../settings/types'

interface TranscribeResponse {
  text: string
}

/** 按方案返回后端转写 / 合成端点；本地浏览器方案不经过后端，这里只覆盖 api / offline。 */
export function voiceEndpoints(provider: VoiceProvider): {
  transcribe: string
  speech: string
} {
  if (provider === 'offline') {
    return { transcribe: '/voice/local/transcribe', speech: '/voice/local/speech' }
  }
  return { transcribe: '/voice/transcribe', speech: '/voice/speech' }
}

/** 上传音频片段到转写端点，返回转写文本。 */
export async function transcribeAudio(
  baseUrl: string,
  path: string,
  blob: Blob,
): Promise<string> {
  const form = new FormData()
  // 文件名后缀仅作提示，后端按字节内容转写。
  const extension = blob.type.includes('webm')
    ? 'webm'
    : blob.type.includes('mp4') || blob.type.includes('mpeg')
      ? 'mp4'
      : 'audio'
  form.append('file', blob, `clip.${extension}`)
  const response = await postForm<TranscribeResponse>(baseUrl, path, form)
  return response.text
}

/** 调合成端点，返回可播放的音频 Blob（云端为 mp3，离线为 wav）。 */
export async function synthesizeSpeech(
  baseUrl: string,
  path: string,
  text: string,
): Promise<Blob> {
  return postForAudioBlob(baseUrl, path, { text })
}
