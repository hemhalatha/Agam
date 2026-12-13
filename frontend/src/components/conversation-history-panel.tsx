import { useCallback, useEffect, useState, type MouseEvent } from 'react'
import { Clock3, LoaderCircle, MessageSquare, Plus, Trash2, X } from 'lucide-react'
import {
  ConversationApiError,
  deleteConversation,
  getConversations,
  type ConversationSummary,
} from '../lib/conversation-api'

type ConversationHistoryPanelProps = {
  getIdToken: (forceRefresh?: boolean) => Promise<string>
  onAuthExpired: () => void | Promise<void>
  onClose: () => void
  onNewChat: () => void
  onSelect: (conversationId: string) => void
  onDeleted: (conversationId: string) => void
}

const PAGE_SIZE = 50

export default function ConversationHistoryPanel({
  getIdToken,
  onAuthExpired,
  onClose,
  onNewChat,
  onSelect,
  onDeleted,
}: ConversationHistoryPanelProps) {
  const [items, setItems] = useState<ConversationSummary[]>([])
  const [offset, setOffset] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadPage = useCallback(async (nextOffset = 0) => {
    const isFirstPage = nextOffset === 0
    if (isFirstPage) setLoading(true)
    else setLoadingMore(true)
    setError(null)
    try {
      const page = await getConversations(getIdToken, PAGE_SIZE, nextOffset, onAuthExpired)
      setItems((previous) => isFirstPage ? page.data : [...previous, ...page.data])
      setOffset(nextOffset + page.data.length)
      setHasMore(page.meta.has_more)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load chat history.')
    } finally {
      setLoading(false)
      setLoadingMore(false)
    }
  }, [getIdToken, onAuthExpired])

  useEffect(() => {
    void loadPage()
  }, [loadPage])

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [onClose])

  const handleDelete = async (event: MouseEvent<HTMLButtonElement>, conversation: ConversationSummary) => {
    event.stopPropagation()
    if (!window.confirm(`Delete “${conversation.title}”? This also deletes its messages.`)) return

    setDeletingId(conversation.id)
    setError(null)
    try {
      await deleteConversation(getIdToken, conversation.id, onAuthExpired)
      setItems((previous) => previous.filter((item) => item.id !== conversation.id))
      onDeleted(conversation.id)
    } catch (cause) {
      const message = cause instanceof ConversationApiError
        ? cause.message
        : cause instanceof Error ? cause.message : 'Could not delete this conversation.'
      setError(message)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <section className="conversation-history-overlay" role="dialog" aria-modal="true" aria-labelledby="conversation-history-title">
      <header className="conversation-history-header">
        <div className="conversation-history-heading">
          <p>YOUR AGAM ACCOUNT</p>
          <h2 id="conversation-history-title">Conversations</h2>
        </div>
        <button type="button" onClick={onClose} aria-label="Close chat history">
          <X size={20} aria-hidden="true" />
        </button>
      </header>

      <div className="conversation-history-content">
        <button type="button" className="conversation-new-button" onClick={onNewChat}>
          <Plus size={17} aria-hidden="true" /> New chat
        </button>

        {error && (
          <div className="conversation-history-error" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => void loadPage()}>Try again</button>
          </div>
        )}

        {loading ? (
          <p className="conversation-history-status"><LoaderCircle size={17} className="conversation-history-spinner" /> Loading conversations…</p>
        ) : items.length === 0 && !error ? (
          <div className="conversation-history-empty">
            <MessageSquare size={25} aria-hidden="true" />
            <h3>Your conversations will appear here</h3>
            <p>Start a chat with Agam to keep your home search in one place.</p>
          </div>
        ) : (
          <div className="conversation-history-list" aria-label="Saved conversations">
            {items.map((conversation) => (
              <article className="conversation-history-row" key={conversation.id}>
                <button
                  type="button"
                  className="conversation-history-open"
                  onClick={() => onSelect(conversation.id)}
                >
                  <span className="conversation-history-title">{conversation.title}</span>
                  <span className="conversation-history-meta">
                    <Clock3 size={12} aria-hidden="true" />
                    {new Date(conversation.updated_at).toLocaleDateString()}
                    <span aria-hidden="true">·</span>
                    {conversation.message_count} messages
                  </span>
                </button>
                <button
                  type="button"
                  className="conversation-history-delete"
                  onClick={(event) => void handleDelete(event, conversation)}
                  disabled={deletingId === conversation.id}
                  aria-label={`Delete ${conversation.title}`}
                >
                  {deletingId === conversation.id
                    ? <LoaderCircle size={16} className="conversation-history-spinner" />
                    : <Trash2 size={16} aria-hidden="true" />}
                </button>
              </article>
            ))}
          </div>
        )}

        {!loading && hasMore && (
          <button
            type="button"
            className="conversation-history-more"
            onClick={() => void loadPage(offset)}
            disabled={loadingMore}
          >
            {loadingMore ? 'Loading…' : 'Load older conversations'}
          </button>
        )}
      </div>
    </section>
  )
}
