import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowRight, Heart, LogOut, MapPin, MessageCircle, Sparkles } from 'lucide-react'
import './App.css'
import ChatbotWidget from './components/chatbot-widget'
import AuthDialog from './components/auth-dialog'
import { AuthProvider } from './context/auth-provider'
import { useAuth } from './context/use-auth'
import WishlistPanel from './components/wishlist-panel'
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
  userIdRef.current = userId
  const [isChatOpen, setIsChatOpen] = useState(false)
  const [isAuthOpen, setIsAuthOpen] = useState(false)
  const [isWishlistOpen, setIsWishlistOpen] = useState(false)
  const [continueToChat, setContinueToChat] = useState(false)
  const [starterMessage, setStarterMessage] = useState<string | null>(null)
  const [wishlistItems, setWishlistItems] = useState<SavedProperty[]>([])
  const [wishlistLoading, setWishlistLoading] = useState(false)
  const [wishlistError, setWishlistError] = useState<string | null>(null)
  const [wishlistHasMore, setWishlistHasMore] = useState(false)

  const loadWishlist = useCallback(async (offset = 0) => {
    if (!userId) return
    const requestedUserId = userId
    setWishlistLoading(true)
    try {
      const token = await getIdToken()
      const page = await getWishlistItems(token, 100, offset)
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
  }, [getIdToken, userId])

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
    const token = await getIdToken()
    const saved = await saveWishlistItem(token, property)
    if (userIdRef.current !== requestedUserId) return
    setWishlistItems((previous) => {
      const isAlreadySaved = previous.some((item) => item.id === saved.id)
      return isAlreadySaved ? previous : [saved, ...previous]
    })
    setWishlistError(null)
  }

  const handleRemoveProperty = async (property: SavedProperty) => {
    const requestedUserId = userId
    const token = await getIdToken()
    await removeWishlistItem(token, property.id)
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
    if (continueToChat) setIsChatOpen(true)
    setContinueToChat(false)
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

      {user && (
        <ChatbotWidget
          websiteId="agam"
          userId={user.uid}
          getIdToken={getIdToken}
          isOpen={isChatOpen}
          starterMessage={starterMessage}
          onOpenChange={setIsChatOpen}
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
