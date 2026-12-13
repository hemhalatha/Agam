import { useEffect, useRef, useState, type FormEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { ArrowLeft, History, MessageCircle, Send, X } from 'lucide-react'
import { v4 as uuidv4 } from 'uuid'
import PropertyCard from './property-card'
import {
  ConversationApiError,
  getConversation,
} from '../lib/conversation-api'
import {
  canonicalizeListingUrl,
  type PropertyListing,
  type SavedProperty,
} from '../lib/wishlist-api'

type ChatMessage = {
  id: string
  text: string
  sender: 'user' | 'bot'
  properties?: PropertyListing[]
}

type ChatbotWidgetProps = {
  websiteId: string
  userId: string
  conversationId: string
  getIdToken: (forceRefresh?: boolean) => Promise<string>
  onAuthExpired: () => void | Promise<void>
  isOpen: boolean
  starterMessage: string | null
  onOpenChange: (isOpen: boolean) => void
  onOpenHistory: () => void
  wishlistItems: SavedProperty[]
  onSaveProperty: (property: PropertyListing) => Promise<void>
  onRemoveProperty: (property: SavedProperty) => Promise<void>
}

type ServerMessage = {
  type: 'authenticated' | 'bot_response' | 'tool_call' | 'error'
  content?: string
  properties?: PropertyListing[]
}

const websocketBaseUrl = import.meta.env.VITE_BACKEND_WS_URL ?? 'ws://127.0.0.1:8000'

export default function ChatbotWidget({
  websiteId,
  userId,
  conversationId,
  getIdToken,
  onAuthExpired,
  isOpen,
  starterMessage,
  onOpenChange,
  onOpenHistory,
  wishlistItems,
  onSaveProperty,
  onRemoveProperty,
}: ChatbotWidgetProps) {
  const reduceMotion = useReducedMotion()
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [inputMessage, setInputMessage] = useState('')
  const [isTyping, setIsTyping] = useState(false)
  const [socketStatus, setSocketStatus] = useState<'connecting' | 'ready' | 'reconnecting' | 'error' | 'disconnected'>('disconnected')
  const [historyStatus, setHistoryStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [historyRetry, setHistoryRetry] = useState(0)
  const [loadedConversationId, setLoadedConversationId] = useState<string | null>(null)
  const socketRef = useRef<WebSocket | null>(null)
  const messagesEndRef = useRef<HTMLDivElement | null>(null)
  const inputRef = useRef<HTMLTextAreaElement | null>(null)

  useEffect(() => {
    let active = true
    setMessages([])
    setLoadedConversationId(null)
    setHistoryStatus('loading')
    setHistoryError(null)

    const loadConversation = async () => {
      let canOpen = false
      try {
        const conversation = await getConversation(getIdToken, conversationId, onAuthExpired)
        if (!active) return
        setMessages(conversation.messages.map((message) => ({
          id: message.id,
          text: message.content,
          sender: message.role === 'user' ? 'user' : 'bot',
          properties: message.properties ?? undefined,
        })))
        canOpen = true
      } catch (cause) {
        if (!active) return
        if (cause instanceof ConversationApiError && cause.status === 404) {
          canOpen = true
        } else {
          setHistoryError(cause instanceof Error ? cause.message : 'Could not load this conversation.')
        }
      } finally {
        if (active) {
          setHistoryStatus(canOpen ? 'ready' : 'error')
          if (canOpen) setLoadedConversationId(conversationId)
        }
      }
    }

    void loadConversation()
    return () => { active = false }
  }, [conversationId, getIdToken, historyRetry, onAuthExpired, userId])

  useEffect(() => {
    if (!isOpen) return

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    inputRef.current?.focus()
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onOpenChange(false)
    }
    window.addEventListener('keydown', closeOnEscape)

    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [isOpen, onOpenChange])

  useEffect(() => {
    if (isOpen && starterMessage) setInputMessage(starterMessage)
  }, [isOpen, starterMessage])

  useEffect(() => {
    if (!isOpen || historyStatus !== 'ready' || loadedConversationId !== conversationId) return

    let shouldReconnect = true
    let reconnectAttempts = 0
    const maxReconnectAttempts = 3
    let reconnectTimer: number | undefined

    const connect = () => {
      setSocketStatus('connecting')
      const socket = new WebSocket(
        `${websocketBaseUrl}/ws/${encodeURIComponent(websiteId)}/${encodeURIComponent(conversationId)}`,
      )
      socketRef.current = socket

      socket.onopen = async () => {
        try {
          const idToken = await getIdToken(true)
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: 'auth', idToken }))
          }
        } catch {
          setSocketStatus('error')
          setMessages((previous) => [
            ...previous,
            { id: uuidv4(), text: 'Your sign-in session could not be verified. Please sign in again.', sender: 'bot' },
          ])
          socket.close(4401, 'Authentication failed')
        }
      }
      socket.onmessage = (event: MessageEvent<string>) => {
        let data: ServerMessage
        try {
          data = JSON.parse(event.data) as ServerMessage
        } catch {
          setMessages((previous) => [
            ...previous,
            { id: uuidv4(), text: 'Agam sent an unreadable response. Please try again.', sender: 'bot' },
          ])
          return
        }

        if (data.type === 'authenticated') {
          reconnectAttempts = 0
          setSocketStatus('ready')
          setIsTyping(false)
        } else if (data.type === 'bot_response' || data.type === 'error') {
          setMessages((previous) => [
            ...previous,
            {
              id: uuidv4(),
              text: data.type === 'error' ? `Error: ${data.content ?? 'Please try again.'}` : data.content ?? '',
              sender: 'bot',
              properties: data.type === 'bot_response' && Array.isArray(data.properties)
                ? data.properties
                : undefined,
            },
          ])
          setIsTyping(false)
        } else if (data.type === 'tool_call') {
          const approved = window.confirm(`Approve this action?\n${data.content ?? ''}`)
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ approval: approved ? 'yes' : 'no' }))
          }
        }
      }

      socket.onclose = (event: CloseEvent) => {
        if (socketRef.current === socket) socketRef.current = null
        if (event.code === 4401 || event.code === 4403) {
          setSocketStatus('error')
          if (event.code === 4401) void onAuthExpired()
          setMessages((previous) => [
            ...previous,
            {
              id: uuidv4(),
              text: event.code === 4401
                ? 'Your sign-in session could not be verified. Please sign in again.'
                : 'You do not have access to this conversation.',
              sender: 'bot',
            },
          ])
        } else if (event.code === 4404) {
          setSocketStatus('error')
          setMessages((previous) => [
            ...previous,
            { id: uuidv4(), text: 'This conversation no longer exists. Start a new chat to continue.', sender: 'bot' },
          ])
        } else if (event.code !== 1000 && event.code !== 4001 && event.code !== 4002 && shouldReconnect) {
          if (reconnectAttempts < maxReconnectAttempts) {
            const delay = Math.min(1000 * (2 ** reconnectAttempts), 8000)
            reconnectAttempts += 1
            setSocketStatus('reconnecting')
            reconnectTimer = window.setTimeout(connect, delay)
          } else {
            setSocketStatus('error')
            setMessages((previous) => [
              ...previous,
              { id: uuidv4(), text: 'Chat could not reconnect. Check your connection and reopen chat to try again.', sender: 'bot' },
            ])
          }
        } else {
          setSocketStatus('disconnected')
        }
      }

      socket.onerror = () => {
        setIsTyping(false)
        if (shouldReconnect) setSocketStatus('reconnecting')
      }
    }

    connect()
    return () => {
      shouldReconnect = false
      if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer)
      socketRef.current?.close(1000, 'Chat closed')
      socketRef.current = null
      setIsTyping(false)
      setSocketStatus('disconnected')
    }
  }, [conversationId, getIdToken, historyStatus, isOpen, loadedConversationId, onAuthExpired, userId, websiteId])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth' })
  }, [messages, reduceMotion])

  const handleSendMessage = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const content = inputMessage.trim()
    const socket = socketRef.current
    if (!content || socketStatus !== 'ready' || !socket || socket.readyState !== WebSocket.OPEN) return

    setMessages((previous) => [...previous, { id: uuidv4(), text: content, sender: 'user' }])
    setInputMessage('')
    setIsTyping(true)
    socket.send(JSON.stringify({ content }))
  }

  return (
    <AnimatePresence>
      {isOpen ? (
        <motion.section
          initial={reduceMotion ? false : { opacity: 0 }}
          animate={reduceMotion ? undefined : { opacity: 1 }}
          exit={reduceMotion ? undefined : { opacity: 0 }}
          role="dialog"
          aria-modal="true"
          aria-label="Chat with Agam"
          className="chat-fullscreen fixed inset-0 z-[100] flex h-[100dvh] w-screen flex-col bg-white text-slate-900"
        >
          <header className="flex shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4 py-3 sm:px-8">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => onOpenChange(false)}
                className="rounded-full p-2 text-slate-600 transition hover:bg-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-700"
                aria-label="Back to Agam home"
              >
                <ArrowLeft size={21} aria-hidden="true" />
              </button>
              <div>
                <h2 className="font-semibold tracking-tight">Agam</h2>
                <p className="text-xs text-slate-500">Home discovery assistant</p>
              </div>
            </div>
            <div className="chat-header-actions">
              <button
                type="button"
                onClick={onOpenHistory}
                className="chat-history-button"
              >
                <History size={17} aria-hidden="true" />
                <span>History</span>
              </button>
              <button
                type="button"
                onClick={() => onOpenChange(false)}
                className="rounded-full p-2 text-slate-600 transition hover:bg-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-700"
                aria-label="Close chat"
              >
                <X size={21} aria-hidden="true" />
              </button>
            </div>
          </header>

          <div className="mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col px-4 sm:px-8">
            <div className="flex-1 space-y-6 overflow-y-auto py-6 sm:py-10" aria-live="polite">
              {historyStatus === 'loading' && (
                <p className="text-center text-sm text-slate-500" role="status">Loading this conversation…</p>
              )}
              {historyStatus === 'error' && (
                <div className="conversation-load-error" role="alert">
                  <p>{historyError ?? 'This conversation could not be loaded.'}</p>
                  <button type="button" onClick={() => setHistoryRetry((value) => value + 1)}>Try again</button>
                </div>
              )}
              {messages.length === 0 && (
                <div className="mx-auto mt-[8vh] max-w-2xl text-center">
                  <p className="mb-3 text-sm font-semibold uppercase tracking-[.16em] text-emerald-800">Agam · Home discovery</p>
                  <h1 className="text-3xl font-medium tracking-tight text-slate-900 sm:text-5xl">Let’s find a place that feels right.</h1>
                  <p className="mx-auto mt-4 max-w-xl text-base leading-7 text-slate-600">Share your location, budget, and what matters most. I’ll help you explore your options.</p>
                </div>
              )}
              {messages.map((message) => {
                const verifiedProperties = (message.properties ?? []).filter(
                  (property) => property.verification_status !== 'unverified' && property.details?.verification_status !== 'unverified',
                )
                const unverifiedProperties = (message.properties ?? []).filter(
                  (property) => property.verification_status === 'unverified' || property.details?.verification_status === 'unverified',
                )
                const renderPropertyCard = (property: PropertyListing, propertyIndex: number) => {
                  const savedItem = wishlistItems.find((item) => {
                    try {
                      return canonicalizeListingUrl(item.url) === canonicalizeListingUrl(property.url)
                    } catch {
                      return false
                    }
                  })
                  return (
                    <PropertyCard
                      key={`${property.url}-${propertyIndex}`}
                      property={property}
                      savedItem={savedItem}
                      onSave={onSaveProperty}
                      onRemove={onRemoveProperty}
                    />
                  )
                }
                return (
                <div key={message.id} className={`flex ${message.sender === 'user' ? 'justify-end' : 'justify-start'}`}>
                  <div className={`max-w-[95%] break-words rounded-2xl px-4 py-3 sm:max-w-[86%] sm:px-6 ${message.sender === 'user' ? 'bg-emerald-800 text-white' : 'bg-slate-50 text-slate-800 ring-1 ring-slate-200'}`}>
                    {message.sender === 'bot' ? (
                      <div className="chat-markdown">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            a: ({ children, ...props }) => (
                              <a {...props} target="_blank" rel="noopener noreferrer">{children}</a>
                            ),
                            table: ({ children }) => message.properties?.length
                              ? null
                              : <div className="chat-markdown-table"><table>{children}</table></div>,
                          }}
                        >
                          {message.text}
                        </ReactMarkdown>
                        {verifiedProperties.length > 0 && (
                          <section className="property-result-group" aria-label="Verified matches">
                            {unverifiedProperties.length > 0 && <h3>Verified matches</h3>}
                            {verifiedProperties.map(renderPropertyCard)}
                          </section>
                        )}
                        {unverifiedProperties.length > 0 && (
                          <section className="property-result-group unverified" aria-label="Candidates needing verification">
                            <h3>Candidates needing verification</h3>
                            {unverifiedProperties.map(renderPropertyCard)}
                          </section>
                        )}
                      </div>
                    ) : message.text}
                  </div>
                </div>
                )
              })}
              {isTyping && <p className="text-sm text-slate-500" role="status">Agam is preparing a response…</p>}
              <div ref={messagesEndRef} />
            </div>

            <form onSubmit={handleSendMessage} className="shrink-0 border-t border-slate-200 bg-white py-4 sm:py-6">
              {historyStatus === 'ready' && socketStatus !== 'ready' && (
                <p className="mb-2 text-center text-xs text-slate-500" role="status">
                  {socketStatus === 'connecting' && 'Connecting securely to Agam…'}
                  {socketStatus === 'reconnecting' && 'Connection interrupted. Reconnecting…'}
                  {socketStatus === 'error' && 'Chat authentication failed. Please close chat and sign in again.'}
                  {socketStatus === 'disconnected' && 'Chat is disconnected. Close and reopen chat to reconnect.'}
                </p>
              )}
              <div className="flex items-end gap-3 rounded-2xl border border-slate-300 bg-white p-2 shadow-sm focus-within:border-emerald-700 focus-within:ring-2 focus-within:ring-emerald-100">
                <label className="sr-only" htmlFor="agam-chat-message">Your message</label>
                <textarea
                  ref={inputRef}
                  id="agam-chat-message"
                  value={inputMessage}
                  onChange={(event) => setInputMessage(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' && !event.shiftKey) {
                      event.preventDefault()
                      event.currentTarget.form?.requestSubmit()
                    }
                  }}
                  placeholder="Tell Agam what you’re looking for…"
                  rows={1}
                  className="max-h-36 min-h-11 min-w-0 flex-1 resize-y bg-transparent px-3 py-3 text-sm outline-none placeholder:text-slate-400"
                />
                <button type="submit" disabled={socketStatus !== 'ready'} className="mb-1 rounded-xl bg-emerald-800 p-3 text-white transition hover:bg-emerald-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-700 disabled:cursor-not-allowed disabled:opacity-50" aria-label="Send message">
                  <Send size={19} aria-hidden="true" />
                </button>
              </div>
              <p className="mt-2 text-center text-xs text-slate-400">Agam can make mistakes. Verify property details with the listing source.</p>
            </form>
          </div>
        </motion.section>
      ) : (
        <motion.button
          initial={reduceMotion ? false : { scale: 0 }}
          animate={reduceMotion ? undefined : { scale: 1 }}
          exit={reduceMotion ? undefined : { scale: 0 }}
          whileHover={reduceMotion ? undefined : { scale: 1.05 }}
          whileTap={reduceMotion ? undefined : { scale: 0.96 }}
          onClick={() => onOpenChange(true)}
          className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-full bg-emerald-800 px-5 py-3 text-white shadow-lg transition-colors hover:bg-emerald-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-700"
          aria-label="Open Agam chat"
        >
          <MessageCircle size={22} aria-hidden="true" />
          <span className="text-sm font-medium">Chat with Agam</span>
        </motion.button>
      )}
    </AnimatePresence>
  )
}
