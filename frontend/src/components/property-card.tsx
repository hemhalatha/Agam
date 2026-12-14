import { useState } from 'react'
import { ArrowUpRight, Heart } from 'lucide-react'
import { mapPropertyCardData } from '../lib/property-card-data'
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
  const card = mapPropertyCardData(property)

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
      <div className="property-card-content">
        <header className="property-card-header">
          <div className="property-card-heading">
            {card.title && <h3>{card.title}</h3>}
            {card.status && <span className="property-card-status">{card.status}</span>}
          </div>
          {card.price && (
            <div className="property-card-price">
              <span>{card.priceLabel}</span>
              <strong>{card.price}</strong>
            </div>
          )}
        </header>

        {card.facts.length > 0 && (
          <dl className="property-card-facts">
            {card.facts.map(({ field, label, value }) => (
              <div className="property-card-fact" key={field}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        )}

        {(card.evidence.length > 0 || card.locationEvidence.length > 0) && (
          <details className="property-evidence">
            <summary>Source evidence</summary>
            {[...card.evidence].map(({ field, quote, sourceUrl }) => (
              <dl key={field}>
                <dt>{field.replace(/_/g, ' ')}</dt>
                <dd>“{quote}”</dd>
                <a href={sourceUrl} target="_blank" rel="noopener noreferrer">Open source</a>
              </dl>
            ))}
            {card.locationEvidence.map((evidence, index) => (
              <dl key={`${evidence.component}-${evidence.source_type}-${index}`}>
                <dt>{evidence.component} · {evidence.source_type.replace(/_/g, ' ')}</dt>
                <dd>{evidence.value} — “{evidence.quote}”</dd>
                <a href={evidence.source_url} target="_blank" rel="noopener noreferrer">Open source</a>
              </dl>
            ))}
          </details>
        )}
      </div>

      <div className="property-card-actions">
        <a className="property-view-listing" href={property.url} target="_blank" rel="noopener noreferrer">
          View Listing <ArrowUpRight size={16} aria-hidden="true" />
        </a>
        <button
          type="button"
          className={`property-save-button${savedItem ? ' is-saved' : ''}`}
          onClick={() => void toggleSaved()}
          disabled={working}
          aria-pressed={Boolean(savedItem)}
          aria-label={savedItem ? `Remove ${card.title || 'property'} from saved homes` : `Save ${card.title || 'property'}`}
        >
          <Heart size={18} fill={savedItem ? 'currentColor' : 'none'} aria-hidden="true" />
          <span>{working ? 'Saving…' : savedItem ? 'Saved' : 'Save'}</span>
        </button>
      </div>
      {error && <p className="property-card-error" role="alert">{error}</p>}
    </article>
  )
}
