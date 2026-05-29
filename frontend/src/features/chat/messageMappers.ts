import type {
  ChatAttachment as ApiChatAttachment,
  ChatResponse,
  ConversationMessage,
  ConversationSummary,
  SourceSnippet,
} from '../../api/types'
import type {
  ChatAttachment,
  ChatConversationSummary,
  ChatMessage,
} from './types'
import { buildChatAttachmentContentUrl } from '../../api/chatApi'

interface AttachmentUrlOptions {
  apiBaseUrl: string
  userId?: string | null
}

export function mapSources(sources: SourceSnippet[]): ChatMessage['sources'] {
  return sources.map((source) => ({
    fileName: source.file_name,
    snippet: source.snippet,
    score: source.score,
  }))
}

export function mapAttachments(
  attachments: ApiChatAttachment[],
  options?: AttachmentUrlOptions,
): ChatAttachment[] {
  return attachments.map((attachment) => ({
    id: attachment.attachment_id,
    kind: attachment.kind,
    mimeType: attachment.mime_type,
    fileName: attachment.file_name,
    fileSize: attachment.file_size,
    summary: attachment.summary,
    extractedText: attachment.extracted_text,
    createdAt: attachment.created_at,
    contentUrl: options
      ? buildChatAttachmentContentUrl(
          options.apiBaseUrl,
          attachment.attachment_id,
          options.userId,
        )
      : undefined,
  }))
}

// 后端 grounding（snake_case，可空）映射成 ChatMessage 的 camelCase 结构。
export function mapGrounding(
  grounding: ChatResponse['grounding'],
): ChatMessage['grounding'] {
  if (!grounding) {
    return undefined
  }
  return {
    answerFound: grounding.answer_found,
    topScore: grounding.top_score,
    contributionSuggestion: grounding.contribution_suggestion
      ? {
          title: grounding.contribution_suggestion.title,
          content: grounding.contribution_suggestion.content,
          board: grounding.contribution_suggestion.board,
        }
      : null,
  }
}

export function mapConversationSummary(
  summary: ConversationSummary,
): ChatConversationSummary {
  return {
    id: summary.conversation_id,
    title: summary.title,
    preview: summary.last_message_preview,
    createdAt: summary.created_at,
    updatedAt: summary.updated_at,
    lastMessageAt: summary.last_message_at,
    messageCount: summary.message_count,
  }
}

export function mapConversationMessages(
  messages: ConversationMessage[],
  options?: AttachmentUrlOptions,
): ChatMessage[] {
  return messages.map((message) => ({
    id: message.message_id,
    role: message.role,
    content: message.content,
    status: 'sent',
    createdAt: message.created_at,
    mode: message.mode ?? undefined,
    attachments: mapAttachments(message.attachments ?? [], options),
    sources:
      message.role === 'assistant' ? mapSources(message.sources ?? []) : undefined,
  }))
}