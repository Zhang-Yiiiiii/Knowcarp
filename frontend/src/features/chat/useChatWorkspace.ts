import { useCallback, useEffect, useRef, useState } from 'react'
import type { SetURLSearchParams } from 'react-router-dom'
import { fetchConversationMessages } from '../../api/chatApi'
import { ApiError } from '../../api/client'
import { mapConversationMessages } from './messageMappers'
import type { ChatConversationSummary, ChatMessage } from './types'
import { useChat } from './useChat'
import { useConversationHistory } from './useConversationHistory'

const CONVERSATION_PARAM = 'conversation_id'

export interface UseChatWorkspaceOptions {
  apiBaseUrl: string
  userId: string
  enableStreaming?: boolean
  searchParams: URLSearchParams
  setSearchParams: SetURLSearchParams
}

export interface UseChatWorkspaceResult {
  messages: ChatMessage[]
  isSending: boolean
  chatError: string | null
  send: (content: string, files?: File[]) => Promise<void>
  startNewConversation: () => void
  activeConversationId: string | null
  isLoadingConversation: boolean
  conversationLoadError: string | null
  conversations: ChatConversationSummary[]
  conversationSearchText: string
  setConversationSearchText: (value: string) => void
  isLoadingConversations: boolean
  conversationListError: string | null
  deletingConversationId: string | null
  openConversation: (conversationId: string) => void
  deleteConversationById: (conversationId: string) => Promise<void>
}

export function useChatWorkspace({
  apiBaseUrl,
  userId,
  enableStreaming = false,
  searchParams,
  setSearchParams,
}: UseChatWorkspaceOptions): UseChatWorkspaceResult {
  const {
    messages,
    conversationId,
    isSending,
    error: chatError,
    send: sendChat,
    hydrateConversation,
    reset,
  } = useChat({ apiBaseUrl, userId, enableStreaming })
  const history = useConversationHistory({ apiBaseUrl, userId })
  const [isLoadingConversation, setIsLoadingConversation] = useState(false)
  const [conversationLoadError, setConversationLoadError] = useState<string | null>(
    null,
  )
  const activeConversationId = searchParams.get(CONVERSATION_PARAM)
  const hydratedConversationIdRef = useRef<string | null>(null)
  const conversationIdRef = useRef<string | null>(conversationId)

  useEffect(() => {
    conversationIdRef.current = conversationId
    if (conversationId && messages.length > 0) {
      hydratedConversationIdRef.current = conversationId
    }
  }, [conversationId, messages.length])

  const updateConversationParam = useCallback(
    (conversationId: string | null) => {
      const nextParams = new URLSearchParams(searchParams)
      if (conversationId) {
        nextParams.set(CONVERSATION_PARAM, conversationId)
      } else {
        nextParams.delete(CONVERSATION_PARAM)
      }
      setSearchParams(nextParams, { replace: true })
    },
    [searchParams, setSearchParams],
  )

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!activeConversationId) {
      hydratedConversationIdRef.current = null
      setIsLoadingConversation(false)
      setConversationLoadError(null)
      return
    }

    if (activeConversationId === hydratedConversationIdRef.current) {
      setIsLoadingConversation(false)
      setConversationLoadError(null)
      return
    }

    const selectedConversationId = activeConversationId
    let cancelled = false
    const shouldClearThread =
      selectedConversationId !== conversationIdRef.current
    setIsLoadingConversation(true)
    setConversationLoadError(null)

    if (shouldClearThread) {
      hydrateConversation(selectedConversationId, [])
    }

    async function loadConversation() {
      try {
        const response = await fetchConversationMessages(
          apiBaseUrl,
          selectedConversationId,
          { userId },
        )
        if (cancelled) {
          return
        }
        hydratedConversationIdRef.current = response.conversation_id
        hydrateConversation(
          response.conversation_id,
          mapConversationMessages(response.messages, {
            apiBaseUrl,
            userId,
          }),
        )
      } catch (err) {
        if (cancelled) {
          return
        }
        const message =
          err instanceof ApiError ? err.message : '加载会话失败，请稍后重试。'
        setConversationLoadError(message)
      } finally {
        if (!cancelled) {
          setIsLoadingConversation(false)
        }
      }
    }

    void loadConversation()

    return () => {
      cancelled = true
    }
  }, [activeConversationId, apiBaseUrl, hydrateConversation, userId])
  /* eslint-enable react-hooks/set-state-in-effect */

  useEffect(() => {
    if (!conversationId || conversationId === activeConversationId) {
      return
    }
    updateConversationParam(conversationId)
  }, [activeConversationId, conversationId, updateConversationParam])

  const send = useCallback(
    async (content: string, files: File[] = []) => {
      await sendChat(content, files)
      await history.reload()
    },
    [history, sendChat],
  )

  const startNewConversation = useCallback(() => {
    updateConversationParam(null)
    hydratedConversationIdRef.current = null
    setConversationLoadError(null)
    reset()
  }, [reset, updateConversationParam])

  const openConversation = useCallback(
    (conversationId: string) => {
      updateConversationParam(conversationId)
    },
    [updateConversationParam],
  )

  const deleteConversationById = useCallback(
    async (conversationId: string) => {
      const removed = await history.removeConversation(conversationId)
      if (removed && conversationId === activeConversationId) {
        startNewConversation()
      }
    },
    [activeConversationId, history, startNewConversation],
  )

  return {
    messages,
    isSending,
    chatError,
    send,
    startNewConversation,
    activeConversationId,
    isLoadingConversation,
    conversationLoadError,
    conversations: history.conversations,
    conversationSearchText: history.searchText,
    setConversationSearchText: history.setSearchText,
    isLoadingConversations: history.isLoading,
    conversationListError: history.error,
    deletingConversationId: history.deletingConversationId,
    openConversation,
    deleteConversationById,
  }
}