import { useState } from 'react'
import { ExternalLink, Heart } from 'lucide-react'
import type { PropertyListing, SavedProperty } from '../lib/wishlist-api'

type PropertyCardProps = {
  property: PropertyListing
  savedItem?: SavedProperty
  onSave: (property: PropertyListing) => Promise<void>
  onRemove: (property: SavedProperty) => Promise<void>
}

export default function PropertyCard({ property, savedItem, onSave, onRemove }: PropertyCardProps) {
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const toggleSaved = async () => {
    setWorking(true)
    setError(null)
    try {
      if (savedItem) await onRemove(savedItem)
      else await onSave(property)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update your wishlist.')
    } finally {
      setWorking(false)
    }
  }

  return (
    <article className="property-card">
      <div className="property-card-copy">
        <h3>{property.title}</h3>
        <p>{property.summary || 'Open the source listing for more details.'}</p>
        {property.retrieved_at && (
          <small>Found {new Date(property.retrieved_at).toLocaleDateString()}</small>
        )}
      </div>
      <div className="property-card-actions">
        <a href={property.url} target="_blank" rel="noopener noreferrer">
          View listing <ExternalLink size={15} aria-hidden="true" />
        </a>
        <button
          type="button"
          className={`property-save-button${savedItem ? ' is-saved' : ''}`}
          onClick={() => void toggleSaved()}
          disabled={working}
          aria-pressed={Boolean(savedItem)}
          aria-label={savedItem ? `Remove ${property.title} from saved homes` : `Save ${property.title}`}
        >
          <Heart size={18} fill={savedItem ? 'currentColor' : 'none'} aria-hidden="true" />
          <span>{working ? 'Saving…' : savedItem ? 'Saved' : 'Save'}</span>
        </button>
      </div>
      {error && <p className="property-card-error" role="alert">{error}</p>}
    </article>
  )
}
