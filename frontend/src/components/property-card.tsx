import { useState } from 'react'
import { ArrowUpRight, Heart } from 'lucide-react'
import type {
  PropertyFieldEvidence,
  PropertyListing,
  PropertyLocationEvidence,
  SavedProperty,
} from '../lib/wishlist-api'

type PropertyCardProps = {
  property: PropertyListing
  savedItem?: SavedProperty
  onSave: (property: PropertyListing) => Promise<void>
  onRemove: (property: SavedProperty) => Promise<void>
}

const propertyFactFields = [
  ['bhk', 'Bedrooms'],
  ['property_type', 'Property type'],
  ['area', 'Area'],
  ['exact_location', 'Location'],
  ['transaction_type', 'Transaction'],
  ['floor', 'Floor'],
  ['building_age', 'Building age'],
  ['bathrooms', 'Bathrooms'],
  ['furnishing', 'Furnishing'],
  ['parking', 'Parking'],
  ['balcony', 'Balcony'],
  ['terrace', 'Terrace'],
  ['facing', 'Facing'],
  ['contact_details', 'Contact'],
] as const

type PropertyFactField = (typeof propertyFactFields)[number][0]

function hasSourceEvidence(
  value: unknown,
  evidence: PropertyFieldEvidence | undefined,
): value is string {
  return (
    typeof value === 'string' &&
    value.trim().length > 0 &&
    typeof evidence?.quote === 'string' &&
    evidence.quote.trim().length > 0 &&
    typeof evidence.source_url === 'string' &&
    evidence.source_url.trim().length > 0
  )
}

function hasLocationEvidence(evidence: unknown): evidence is PropertyLocationEvidence {
  if (typeof evidence !== 'object' || evidence === null) return false
  const candidate = evidence as Partial<PropertyLocationEvidence>
  return (
    typeof candidate.value === 'string' &&
    candidate.value.trim().length > 0 &&
    typeof candidate.quote === 'string' &&
    candidate.quote.trim().length > 0 &&
    typeof candidate.source_url === 'string' &&
    candidate.source_url.trim().length > 0
  )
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

  const details = property.details
  const rawFieldEvidence: unknown = details?.field_evidence
  const fieldEvidence =
    typeof rawFieldEvidence === 'object' && rawFieldEvidence !== null
      ? rawFieldEvidence as Record<string, PropertyFieldEvidence>
      : {}
  const availableFacts = propertyFactFields.flatMap(([field, label]) => {
    const value = details?.[field as PropertyFactField]
    const evidence = fieldEvidence[field]
    if (field === 'exact_location' && details?.location_provenance?.status === 'conflicting') {
      return []
    }
    return hasSourceEvidence(value, evidence)
      ? [{ field, label, value: value.trim(), evidence }]
      : []
  })
  const priceEvidence = fieldEvidence.price
  const price = hasSourceEvidence(details?.price, priceEvidence) ? details.price.trim() : null
  const transactionEvidence = fieldEvidence.transaction_type
  const transaction = hasSourceEvidence(details?.transaction_type, transactionEvidence)
    ? details.transaction_type.toLowerCase()
    : ''
  const priceLabel = transaction.includes('rent')
    ? 'Rent'
    : transaction.includes('sale') || transaction.includes('sell')
      ? 'Asking price'
      : 'Price'
  const verificationStatus = property.verification_status ?? details?.verification_status
  const evidencedFieldNames = new Set([
    ...availableFacts.map(({ field }) => field),
    ...(price ? ['price'] : []),
  ])
  const evidenceEntries = Object.entries(fieldEvidence).filter(
    ([field, evidence]) =>
      evidencedFieldNames.has(field) &&
      typeof evidence?.quote === 'string' &&
      evidence.quote.trim().length > 0 &&
      typeof evidence.source_url === 'string' &&
      evidence.source_url.trim().length > 0,
  )
  const rawLocationEvidence: unknown = details?.location_provenance?.evidence
  const locationEvidence = Array.isArray(rawLocationEvidence)
    ? rawLocationEvidence.filter(hasLocationEvidence)
    : []
  const title = property.title?.trim()

  return (
    <article className="property-card">
      <div className="property-card-content">
        <header className="property-card-header">
          <div className="property-card-heading">
            {verificationStatus && (
              <span className={`property-verification-badge ${verificationStatus}`}>
                {verificationStatus === 'verified' ? 'Verified match' : 'Needs verification'}
              </span>
            )}
            {title && <h3>{title}</h3>}
          </div>
          {price && (
            <div className="property-card-price">
              <span>{priceLabel}</span>
              <strong>{price}</strong>
            </div>
          )}
        </header>

        {availableFacts.length > 0 && (
          <dl className="property-card-facts">
            {availableFacts.map(({ field, label, value }) => (
              <div className="property-card-fact" key={field}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        )}

        {(evidenceEntries.length > 0 || locationEvidence.length > 0) && (
          <details className="property-evidence">
            <summary>Source evidence</summary>
            {evidenceEntries.length > 0 && (
              <dl>
                {evidenceEntries.map(([field, evidence]) => (
                  <div key={field}>
                    <dt>{field.replace(/_/g, ' ')}</dt>
                    <dd>“{evidence.quote}”</dd>
                    <a href={evidence.source_url} target="_blank" rel="noopener noreferrer">
                      Open source
                    </a>
                  </div>
                ))}
              </dl>
            )}
            {locationEvidence.length > 0 && (
              <dl>
                {locationEvidence.map((evidence, index) => (
                  <div key={`${evidence.component}-${evidence.source_type}-${index}`}>
                    <dt>{evidence.component} · {evidence.source_type.replace(/_/g, ' ')}</dt>
                    <dd>{evidence.value} — “{evidence.quote}”</dd>
                    <a href={evidence.source_url} target="_blank" rel="noopener noreferrer">
                      Open source
                    </a>
                  </div>
                ))}
              </dl>
            )}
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
          aria-label={savedItem ? `Remove ${title || 'property'} from saved homes` : `Save ${title || 'property'}`}
        >
          <Heart size={18} fill={savedItem ? 'currentColor' : 'none'} aria-hidden="true" />
          <span>{working ? 'Saving…' : savedItem ? 'Saved' : 'Save'}</span>
        </button>
      </div>
      {error && <p className="property-card-error" role="alert">{error}</p>}
    </article>
  )
}
