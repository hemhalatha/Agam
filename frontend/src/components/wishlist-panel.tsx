import { useEffect } from 'react'
import { ArrowLeft, Heart, LoaderCircle } from 'lucide-react'
import PropertyCard from './property-card'
import type { SavedProperty } from '../lib/wishlist-api'

type WishlistPanelProps = {
  items: SavedProperty[]
  loading: boolean
  error: string | null
  hasMore: boolean
  onClose: () => void
  onRetry: () => void
  onRemove: (item: SavedProperty) => Promise<void>
  onLoadMore: () => void
}

export default function WishlistPanel({
  items,
  loading,
  error,
  hasMore,
  onClose,
  onRetry,
  onRemove,
  onLoadMore,
}: WishlistPanelProps) {
  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [onClose])

  return (
    <section className="wishlist-overlay" role="dialog" aria-modal="true" aria-labelledby="wishlist-title">
      <header className="wishlist-header">
        <button type="button" onClick={onClose} aria-label="Close saved homes">
          <ArrowLeft size={20} aria-hidden="true" />
        </button>
        <div>
          <p>YOUR COLLECTION</p>
          <h2 id="wishlist-title">
            Saved homes <span>{items.length}{hasMore ? '+' : ''}</span>
          </h2>
        </div>
      </header>

      <div className="wishlist-content" aria-live="polite">
        {loading && items.length === 0 && (
          <p className="wishlist-status"><LoaderCircle size={18} className="wishlist-spinner" /> Loading saved homes…</p>
        )}
        {error && (
          <div className="wishlist-error" role="alert">
            <p>{error}</p>
            <button type="button" onClick={onRetry}>Try again</button>
          </div>
        )}
        {!loading && !error && items.length === 0 && (
          <div className="wishlist-empty">
            <Heart size={28} aria-hidden="true" />
            <h3>Your saved homes will appear here.</h3>
            <p>Tap Save on a listing during a search to keep it close.</p>
          </div>
        )}
        {items.length > 0 && (
          <div className="wishlist-list">
            {items.map((item) => (
              <PropertyCard
                key={item.id}
                property={item}
                savedItem={item}
                onSave={async () => undefined}
                onRemove={onRemove}
              />
            ))}
          </div>
        )}
        {hasMore && (
          <button type="button" className="wishlist-load-more" onClick={onLoadMore} disabled={loading}>
            {loading ? 'Loading…' : 'Load more'}
          </button>
        )}
      </div>
    </section>
  )
}
