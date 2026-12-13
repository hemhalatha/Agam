import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowRight, Heart, History, LogOut, MapPin, MessageCircle, Sparkles } from 'lucide-react'
import './App.css'
import ChatbotWidget from './components/chatbot-widget'
import AuthDialog from './components/auth-dialog'
import ConversationHistoryPanel from './components/conversation-history-panel'
import { AuthProvider } from './context/auth-provider'
import { useAuth } from './context/use-auth'
import WishlistPanel from './components/wishlist-panel'
import {
  createConversation,
  getConversation,
  ConversationApiError,
} from './lib/conversation-api'
import {
  getWishlistItems,
  removeWishlistItem,
  saveWishlistItem,
  type PropertyListing,
  type SavedProperty,
} from './lib/wishlist-api'

const suggestions = ['A quiet place near work', 'Room for a growing family', 'A first home that feels right']

function App() {
  return (
    <AuthProvider>
      <AgamHome />
    </AuthProvider>
  )
}

function AgamHome() {
  const { user, loading, signOut, getIdToken } = useAuth()
  const userId = user?.uid
  const userIdRef = useRef(userId)
  const conversationInitializationRef = useRef<{ userId: string; promise: Promise<string | null> } | null>(null)
  const openingConversationRef = useRef<{ userId: string; promise: Promise<string> } | null>(null)
  userIdRef.current = userId
  const [isChatOpen, setIsChatOpen] = useState(false)
  const [isAuthOpen, setIsAuthOpen] = useState(false)
  const [isWishlistOpen, setIsWishlistOpen] = useState(false)
  const [isHistoryOpen, setIsHistoryOpen] = useState(false)
  const [historyReturnToChat, setHistoryReturnToChat] = useState(false)
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [activeConversationUserId, setActiveConversationUserId] = useState<string | null>(null)
  const [continueToChat, setContinueToChat] = useState(false)
  const [starterMessage, setStarterMessage] = useState<string | null>(null)
  const [wishlistItems, setWishlistItems] = useState<SavedProperty[]>([])
  const [wishlistLoading, setWishlistLoading] = useState(false)
  const [wishlistError, setWishlistError] = useState<string | null>(null)
  const [conversationError, setConversationError] = useState<string | null>(null)
  const [wishlistHasMore, setWishlistHasMore] = useState(false)

  const rememberConversationId = useCallback((conversationId: string) => {
    openingConversationRef.current = null
    setActiveConversationId(conversationId)
    setActiveConversationUserId(userId ?? null)
    if (!userId) return
    try {
      localStorage.setItem(`agam.activeConversationId.v1.${userId}`, conversationId)
    } catch {
      // Saved conversations remain accessible through the backend history API.
    }
  }, [userId])

  const resolveStoredConversation = useCallback(async (): Promise<string | null> => {
    if (!userId) return null
    const storageKey = `agam.activeConversationId.v1.${userId}`
    let storedId: string | null = null
    try { storedId = localStorage.getItem(storageKey) } catch { /* Browser storage is optional. */ }
    if (!storedId) return null
    try {
      await getConversation(getIdToken, storedId, signOut)
      return storedId
    } catch (error) {
      if (!(error instanceof ConversationApiError) || error.status !== 404) throw error
      try { localStorage.removeItem(storageKey) } catch { /* Browser storage is optional. */ }
      return null
    }
  }, [getIdToken, signOut, userId])

  useEffect(() => {
    if (!userId) {
      setActiveConversationId(null)
      setActiveConversationUserId(null)
      conversationInitializationRef.current = null
      openingConversationRef.current = null
      return
    }

    let active = true
    if (conversationInitializationRef.current?.userId !== userId) {
      conversationInitializationRef.current = { userId, promise: resolveStoredConversation() }
    }
    void conversationInitializationRef.current.promise
      .then((conversationId) => {
        if (active) {
          if (conversationId) rememberConversationId(conversationId)
          else {
            setActiveConversationId(null)
            setActiveConversationUserId(null)
          }
        }
      })
      .catch((error: unknown) => {
        if (active) {
          conversationInitializationRef.current = null
          setConversationError(error instanceof Error ? error.message : 'Could not start a chat.')
        }
      })
    return () => { active = false }
  }, [rememberConversationId, resolveStoredConversation, userId])

  useEffect(() => {
    if (!isChatOpen || !userId) return
    if (activeConversationId && activeConversationUserId === userId) return

    let active = true
    if (conversationInitializationRef.current?.userId !== userId) {
      conversationInitializationRef.current = { userId, promise: resolveStoredConversation() }
    }
    const initialization = conversationInitializationRef.current
    if (openingConversationRef.current?.userId !== userId) {
      openingConversationRef.current = {
        userId,
        promise: initialization.promise.then(async (existingId) => {
          if (existingId) return existingId
          const created = await createConversation(getIdToken, signOut)
          return created.id
        }),
      }
    }
    void openingConversationRef.current.promise
      .then((conversationId) => {
        if (active) {
          rememberConversationId(conversationId)
          setConversationError(null)
        }
      })
      .catch((error: unknown) => {
        if (active) {
          openingConversationRef.current = null
          conversationInitializationRef.current = null
          setConversationError(error instanceof Error ? error.message : 'Could not start a chat.')
        }
      })
    return () => { active = false }
  }, [activeConversationId, activeConversationUserId, getIdToken, isChatOpen, rememberConversationId, resolveStoredConversation, signOut, userId])

  const loadWishlist = useCallback(async (offset = 0) => {
    if (!userId) return
    const requestedUserId = userId
    setWishlistLoading(true)
    try {
      const page = await getWishlistItems(getIdToken, 100, offset, signOut)
      if (userIdRef.current !== requestedUserId) return
      setWishlistItems((previous) => offset === 0 ? page.data : [...previous, ...page.data])
      setWishlistHasMore(page.meta.has_more)
      setWishlistError(null)
    } catch (error) {
      if (userIdRef.current !== requestedUserId) return
      setWishlistError(error instanceof Error ? error.message : 'Could not load saved homes.')
    } finally {
      if (userIdRef.current === requestedUserId) setWishlistLoading(false)
    }
  }, [getIdToken, signOut, userId])

  useEffect(() => {
    setWishlistItems([])
    setWishlistHasMore(false)
    setWishlistError(null)
    if (!userId) {
      return
    }
    void loadWishlist()
  }, [loadWishlist, userId])

  const handleSaveProperty = async (property: PropertyListing) => {
    const requestedUserId = userId
    const saved = await saveWishlistItem(getIdToken, property, signOut)
    if (userIdRef.current !== requestedUserId) return
    setWishlistItems((previous) => {
      const isAlreadySaved = previous.some((item) => item.id === saved.id)
      return isAlreadySaved ? previous : [saved, ...previous]
    })
    setWishlistError(null)
  }

  const handleRemoveProperty = async (property: SavedProperty) => {
    const requestedUserId = userId
    await removeWishlistItem(getIdToken, property.id, signOut)
    if (userIdRef.current !== requestedUserId) return
    setWishlistItems((previous) => previous.filter((item) => item.id !== property.id))
    setWishlistError(null)
  }

  const closeWishlist = useCallback(() => setIsWishlistOpen(false), [])

  const openChat = (prompt?: string) => {
    setIsWishlistOpen(false)
    setStarterMessage(prompt ?? null)
    if (!user) {
      setContinueToChat(true)
      setIsAuthOpen(true)
    } else {
      setIsChatOpen(true)
    }
  }

  const handleAuthenticated = () => {
    setIsAuthOpen(false)
    if (continueToChat) {
      setIsChatOpen(true)
    }
    setContinueToChat(false)
  }

  const openHistory = (fromChat = false) => {
    setHistoryReturnToChat(fromChat)
    setIsChatOpen(false)
    setIsWishlistOpen(false)
    setIsHistoryOpen(true)
  }

  const closeHistory = () => {
    setIsHistoryOpen(false)
    if (historyReturnToChat) setIsChatOpen(true)
    setHistoryReturnToChat(false)
  }

  const startNewConversation = async () => {
    try {
      const created = await createConversation(getIdToken, signOut)
      rememberConversationId(created.id)
      setConversationError(null)
      setStarterMessage(null)
      setHistoryReturnToChat(false)
      setIsHistoryOpen(false)
      setIsChatOpen(true)
    } catch (error) {
      setConversationError(error instanceof Error ? error.message : 'Could not start a new chat.')
    }
  }

  const selectConversation = (conversationId: string) => {
    rememberConversationId(conversationId)
    setStarterMessage(null)
    setHistoryReturnToChat(false)
    setIsHistoryOpen(false)
    setIsChatOpen(true)
  }

  const handleConversationDeleted = (conversationId: string) => {
    if (conversationId === activeConversationId) {
      openingConversationRef.current = null
      conversationInitializationRef.current = userId
        ? { userId, promise: Promise.resolve(null) }
        : null
      setActiveConversationId(null)
      setActiveConversationUserId(null)
      try { localStorage.removeItem(`agam.activeConversationId.v1.${userId}`) } catch { /* Browser storage is optional. */ }
      setStarterMessage(null)
    }
  }

  const handleSignOut = async () => {
    setIsChatOpen(false)
    setIsWishlistOpen(false)
    setWishlistItems([])
    setStarterMessage(null)
    setContinueToChat(false)
    await signOut()
  }

  return (
    <div className="home-page">
      <header className="site-header">
        <a className="brand" href="#home" aria-label="Agam home">
          <span className="brand-mark" aria-hidden="true">A</span>
          <span>agam</span>
        </a>
        <p className="header-note">A more thoughtful way to find home</p>
        {user ? (
          <div className="header-account">
            <span className="header-account-email" title={user.email ?? undefined}>{user.email}</span>
            <button
              className="header-wishlist"
              onClick={() => {
                setIsChatOpen(false)
                setIsWishlistOpen(true)
                if (wishlistItems.length === 0 && !wishlistLoading) void loadWishlist()
              }}
            >
              <Heart size={16} aria-hidden="true" />
              <span>Saved homes</span>
              <span className="header-wishlist-count">
                {wishlistItems.length}{wishlistHasMore ? '+' : ''}
              </span>
            </button>
            <button className="header-history" onClick={() => openHistory()}>
              <History size={15} aria-hidden="true" />
              <span>History</span>
            </button>
            <button className="header-auth" onClick={() => void handleSignOut()}>
              <LogOut size={15} aria-hidden="true" />
              <span>Sign out</span>
            </button>
          </div>
        ) : (
          <button className="header-auth" onClick={() => setIsAuthOpen(true)} disabled={loading}>
            Sign in
          </button>
        )}
        <button className="header-chat" onClick={() => openChat()}>
          <MessageCircle size={17} aria-hidden="true" />
          <span>Talk to Agam</span>
        </button>
      </header>

      <main id="home" className="hero">
        {conversationError && <p role="alert" className="wishlist-error">{conversationError}</p>}
        <section className="hero-copy" aria-labelledby="hero-title">
          <p className="eyebrow"><Sparkles size={15} aria-hidden="true" /> HOME, ON YOUR TERMS</p>
          <h1 id="hero-title">Find a place<br />that feels like <em>yours.</em></h1>
          <p className="hero-description">
            Tell Agam what matters to you. We’ll help you explore homes, make sense of your options, and plan what comes next.
          </p>
          <button className="primary-action" onClick={() => openChat()}>
            Start your search <ArrowRight size={18} aria-hidden="true" />
          </button>
          <p className="privacy-note">Start with a conversation. No forms, no pressure.</p>
        </section>

        <aside className="discovery-card" aria-label="Ideas to get started">
          <div className="card-topline">
            <span className="card-kicker">A GOOD PLACE TO BEGIN</span>
            <MapPin size={18} aria-hidden="true" />
          </div>
          <p className="card-question">What would make a place feel right for you?</p>
          <div className="suggestion-list">
            {suggestions.map((suggestion) => (
              <button key={suggestion} onClick={() => openChat(suggestion)}>
                <span>{suggestion}</span><ArrowRight size={16} aria-hidden="true" />
              </button>
            ))}
          </div>
          <p className="card-footnote">Your search can change as you do.</p>
        </aside>
      </main>

      <footer className="site-footer">
        <span>Agam</span>
        <span>Less searching. More finding.</span>
      </footer>

      {user && activeConversationId && activeConversationUserId === user.uid && (
        <ChatbotWidget
          websiteId="agam"
          userId={user.uid}
          conversationId={activeConversationId}
          getIdToken={getIdToken}
          onAuthExpired={signOut}
          isOpen={isChatOpen}
          starterMessage={starterMessage}
          onOpenChange={setIsChatOpen}
          onOpenHistory={() => openHistory(true)}
          wishlistItems={wishlistItems}
          onSaveProperty={handleSaveProperty}
          onRemoveProperty={handleRemoveProperty}
        />
      )}
      {user && isWishlistOpen && (
        <WishlistPanel
          items={wishlistItems}
          loading={wishlistLoading}
          error={wishlistError}
          hasMore={wishlistHasMore}
          onClose={closeWishlist}
          onRetry={() => void loadWishlist()}
          onRemove={handleRemoveProperty}
          onLoadMore={() => void loadWishlist(wishlistItems.length)}
        />
      )}
      {user && isHistoryOpen && (
        <ConversationHistoryPanel
          getIdToken={getIdToken}
          onAuthExpired={signOut}
          onClose={closeHistory}
          onNewChat={startNewConversation}
          onSelect={selectConversation}
          onDeleted={handleConversationDeleted}
        />
      )}
      {isAuthOpen && (
        <AuthDialog
          onClose={() => {
            setIsAuthOpen(false)
            setContinueToChat(false)
          }}
          onAuthenticated={handleAuthenticated}
        />
      )}
    </div>
  )
}

export default App
