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

  const detailFallback = property.details?.source_coverage === 'snippet'
    ? 'Not found in search snippet'
    : property.details?.source_coverage === 'full'
      ? 'Not stated in listing'
      : property.retrieved_at
        ? 'Details were not extracted for this result'
        : 'Not captured when this home was saved'
  const rentOrSaleLabel = property.details?.transaction_type?.toLowerCase().includes('rent')
    ? 'Rent amount'
    : property.details?.transaction_type?.toLowerCase().includes('sale')
      ? 'Sale amount'
      : 'Rent / sale amount'
  const details = [
    ['Exact location', property.details?.exact_location],
    ['BHK', property.details?.bhk],
    ['Situated floor', property.details?.floor],
    ['Building age', property.details?.building_age],
    [rentOrSaleLabel, property.details?.price],
    ['Contact details', property.details?.contact_details],
    ['Area occupied', property.details?.area],
    ['Parking availability', property.details?.parking],
    ['Balcony', property.details?.balcony],
    ['Terrace', property.details?.terrace],
    ['Property facing', property.details?.facing],
    ['Bathrooms', property.details?.bathrooms],
    ['Furnishing', property.details?.furnishing],
  ] as const
  const primaryPrice = property.details?.price
  const primaryLocation = property.details?.exact_location

  return (
    <article className="property-card">
      <div className="property-card-copy">
        <h3>{property.title}</h3>
        {(primaryPrice || primaryLocation) && (
          <p className="property-card-highlight">
            {primaryPrice && <strong>{primaryPrice}</strong>}
            {primaryPrice && primaryLocation && <span aria-hidden="true"> · </span>}
            {primaryLocation && <strong>{primaryLocation}</strong>}
          </p>
        )}
        {property.summary && <p className="property-card-summary">{property.summary}</p>}
        <dl className="property-card-details">
          {details.map(([label, value]) => (
            <div className="property-card-detail" key={label}>
              <dt>{label}</dt>
              <dd>{value?.trim() || detailFallback}</dd>
            </div>
          ))}
        </dl>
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
