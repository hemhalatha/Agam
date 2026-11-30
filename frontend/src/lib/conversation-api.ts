import type { PropertyListing } from './wishlist-api'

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

export class ConversationApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = 'ConversationApiError'
  }
}

const backendHttpUrl = (import.meta.env.VITE_BACKEND_WS_URL ?? 'ws://127.0.0.1:8000')
  .replace(/^wss:/i, 'https:')
  .replace(/^ws:/i, 'http:')

async function request<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${backendHttpUrl}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })

  if (!response.ok) {
    let message = 'Could not load chat history. Please try again.'
    try {
      const payload = await response.json() as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
      else if (Array.isArray(payload.detail)) {
        message = payload.detail
          .map((item) => typeof item?.msg === 'string' ? item.msg : '')
          .filter(Boolean)
          .join(' ')
      }
    } catch {
      // Keep the user-facing fallback when the server returns no JSON body.
    }
    throw new ConversationApiError(message, response.status)
  }

  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function getConversations(
  token: string,
  limit = 50,
  offset = 0,
): Promise<ConversationPage> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return request<ConversationPage>(`/api/v1/conversations?${query}`, token)
}

export async function getConversation(token: string, id: string): Promise<ConversationDetail> {
  const response = await request<{ data: ConversationDetail }>(
    `/api/v1/conversations/${encodeURIComponent(id)}`,
    token,
  )
  return response.data
}

export function deleteConversation(token: string, id: string): Promise<void> {
  return request<void>(`/api/v1/conversations/${encodeURIComponent(id)}`, token, {
    method: 'DELETE',
  })
}
