import type { PropertyListing } from './wishlist-api'
import { authenticatedFetch, type IdTokenProvider } from './authenticated-fetch'
export { ApiRequestError as ConversationApiError } from './authenticated-fetch'

export type ConversationSummary = {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

export type ConversationMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  properties?: PropertyListing[] | null
  created_at: string
}

export type ConversationDetail = ConversationSummary & {
  messages: ConversationMessage[]
}

type ConversationPage = {
  data: ConversationSummary[]
  meta: { limit: number; offset: number; has_more: boolean }
}

const backendHttpUrl = (import.meta.env.VITE_BACKEND_WS_URL ?? 'ws://127.0.0.1:8000')
  .replace(/^wss:/i, 'https:')
  .replace(/^ws:/i, 'http:')

export function getConversations(
  getIdToken: IdTokenProvider,
  limit = 50,
  offset = 0,
  onAuthExpired?: () => void | Promise<void>,
): Promise<ConversationPage> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return authenticatedFetch(backendHttpUrl, `/api/v1/conversations?${query}`, getIdToken, {}, 'Could not load chat history. Please try again.', onAuthExpired)
}

export async function getConversation(
  getIdToken: IdTokenProvider,
  id: string,
  onAuthExpired?: () => void | Promise<void>,
): Promise<ConversationDetail> {
  const response = await authenticatedFetch<{ data: ConversationDetail }>(
    backendHttpUrl,
    `/api/v1/conversations/${encodeURIComponent(id)}`,
    getIdToken,
    {},
    'Could not load chat history. Please try again.',
    onAuthExpired,
  )
  return response.data
}

export async function createConversation(
  getIdToken: IdTokenProvider,
  onAuthExpired?: () => void | Promise<void>,
): Promise<ConversationSummary> {
  const response = await authenticatedFetch<{ data: ConversationSummary }>(
    backendHttpUrl,
    '/api/v1/conversations',
    getIdToken,
    { method: 'POST' },
    'Could not start a new chat. Please try again.',
    onAuthExpired,
  )
  return response.data
}

export function deleteConversation(
  getIdToken: IdTokenProvider,
  id: string,
  onAuthExpired?: () => void | Promise<void>,
): Promise<void> {
  return authenticatedFetch(backendHttpUrl, `/api/v1/conversations/${encodeURIComponent(id)}`, getIdToken, { method: 'DELETE' }, 'Could not delete this conversation.', onAuthExpired)
}
