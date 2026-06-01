import { useCallback, useDeferredValue, useEffect, useRef, useState } from 'react'
import {
  deleteConversation,
  fetchConversations,
} from '../../api/chatApi'
import { ApiError } from '../../api/client'
import { mapConversationSummary } from './messageMappers'
import type { ChatConversationSummary } from './types'

export interface UseConversationHistoryOptions {
  apiBaseUrl: string
  userId: string
  limit?: number
}

export interface UseConversationHistoryResult {
  conversations: ChatConversationSummary[]
  searchText: string
  setSearchText: (value: string) => void
  isLoading: boolean
  error: string | null
  deletingConversationId: string | null
  reload: () => Promise<void>
  removeConversation: (conversationId: string) => Promise<boolean>
}

export function useConversationHistory({
  apiBaseUrl,
  userId,
  limit = 20,
}: UseConversationHistoryOptions): UseConversationHistoryResult {
  const [conversations, setConversations] = useState<ChatConversationSummary[]>([])
  const [searchText, setSearchText] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deletingConversationId, setDeletingConversationId] = useState<string | null>(null)
  const deferredSearchText = useDeferredValue(searchText)
  const requestIdRef = useRef(0)

  const loadConversations = useCallback(
    async (query: string) => {
      const requestId = requestIdRef.current + 1
      requestIdRef.current = requestId
      setIsLoading(true)
      setError(null)

      try {
        const response = await fetchConversations(apiBaseUrl, {
          userId,
          limit,
          query,
        })
        if (requestId !== requestIdRef.current) {
          return
        }
        setConversations(response.items.map(mapConversationSummary))
      } catch (err) {
        if (requestId !== requestIdRef.current) {
          return
        }
        const message =
          err instanceof ApiError ? err.message : '加载会话列表失败，请稍后重试。'
        setError(message)
      } finally {
        if (requestId === requestIdRef.current) {
          setIsLoading(false)
        }
      }
    },
    [apiBaseUrl, limit, userId],
  )

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    void loadConversations(deferredSearchText)
  }, [deferredSearchText, loadConversations])
  /* eslint-enable react-hooks/set-state-in-effect */

  const reload = useCallback(async () => {
    await loadConversations(searchText)
  }, [loadConversations, searchText])

  const removeConversation = useCallback(
    async (conversationId: string) => {
      setDeletingConversationId(conversationId)
      setError(null)
      try {
        await deleteConversation(apiBaseUrl, conversationId, { userId })
        setConversations((prev) =>
          prev.filter((conversation) => conversation.id !== conversationId),
        )
        return true
      } catch (err) {
        const message =
          err instanceof ApiError
            ? mapDeleteConversationError(err)
            : '删除会话失败，请稍后重试。'
        setError(message)
        return false
      } finally {
        setDeletingConversationId(null)
      }
    },
    [apiBaseUrl, userId],
  )

  return {
    conversations,
    searchText,
    setSearchText,
    isLoading,
    error,
    deletingConversationId,
    reload,
    removeConversation,
  }
}

function mapDeleteConversationError(error: ApiError): string {
  if (error.status === 404) {
    return '删除会话失败，请确认后端已更新并重试。'
  }
  return error.message
}