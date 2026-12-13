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

  const rentOrSaleLabel = property.details?.transaction_type?.toLowerCase().includes('rent')
    ? 'Rent amount'
    : property.details?.transaction_type?.toLowerCase().includes('sale')
      ? 'Sale amount'
      : 'Rent / sale amount'
  const details = [
    ['exact_location', 'Exact location', property.details?.exact_location],
    ['bhk', 'BHK', property.details?.bhk],
    ['floor', 'Situated floor', property.details?.floor],
    ['building_age', 'Building age', property.details?.building_age],
    ['price', rentOrSaleLabel, property.details?.price],
    ['contact_details', 'Contact details', property.details?.contact_details],
    ['area', 'Area occupied', property.details?.area],
    ['parking', 'Parking availability', property.details?.parking],
    ['balcony', 'Balcony', property.details?.balcony],
    ['terrace', 'Terrace', property.details?.terrace],
    ['facing', 'Property facing', property.details?.facing],
    ['bathrooms', 'Bathrooms', property.details?.bathrooms],
    ['furnishing', 'Furnishing', property.details?.furnishing],
  ] as const
  const availableDetails = details.filter(([, , value]) => Boolean(value?.trim()))
  const primaryPrice = property.details?.price
  const primaryLocation = property.details?.exact_location
  const verificationStatus = property.verification_status ?? property.details?.verification_status ?? 'verified'
  const fieldEvidence = property.details?.field_evidence ?? {}
  const evidenceEntries = Object.entries(fieldEvidence)
  const locationProvenance = property.details?.location_provenance
  const locationEvidence = locationProvenance?.evidence ?? []

  return (
    <article className="property-card">
      <div className="property-card-copy">
        <span className={`property-verification-badge ${verificationStatus}`}>
          {verificationStatus === 'verified' ? 'Verified match' : 'Needs verification'}
        </span>
        <h3>{property.title}</h3>
        {(primaryPrice || primaryLocation) && (
          <p className="property-card-highlight">
            {primaryPrice && <strong>{primaryPrice}</strong>}
            {primaryPrice && primaryLocation && <span aria-hidden="true"> · </span>}
            {primaryLocation && <strong>{primaryLocation}</strong>}
          </p>
        )}
        {property.summary && <p className="property-card-summary">{property.summary}</p>}
        {availableDetails.length > 0 && (
          <dl className="property-card-details">
            {availableDetails.map(([field, label, value]) => (
              <div className="property-card-detail" key={field}>
                <dt>{label}</dt>
                <dd>
                  {value?.trim()}
                  {fieldEvidence[field] && (
                    <a
                      className="property-field-evidence-link"
                      href={fieldEvidence[field].source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      title={`Source quote: ${fieldEvidence[field].quote}`}
                      aria-label={`Open source evidence for ${label}`}
                    >
                      Source
                    </a>
                  )}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {property.details?.approx_distance_km != null && (
          <p className="property-distance">
            About {property.details.approx_distance_km} km away
            {property.details.distance_attribution === '© OpenStreetMap contributors' && (
              <> · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a></>
            )}
          </p>
        )}
        {locationProvenance?.landmarks.length ? (
          <p className="property-distance">Nearby landmarks: {locationProvenance.landmarks.join(', ')}</p>
        ) : null}
        {evidenceEntries.length > 0 && (
          <details className="property-evidence">
            <summary>Source evidence ({evidenceEntries.length} fields)</summary>
            <dl>
              {evidenceEntries.map(([field, evidence]) => (
                <div key={field}>
                  <dt>{field.replace(/_/g, ' ')}</dt>
                  <dd>“{evidence.quote}”</dd>
                  <a href={evidence.source_url} target="_blank" rel="noopener noreferrer">Open source</a>
                </div>
              ))}
            </dl>
          </details>
        )}
        {locationProvenance && (
          <details className="property-evidence">
            <summary>
              Location evidence · {locationProvenance.status.replace(/_/g, ' ')}
              {locationEvidence.length ? ` (${locationEvidence.length})` : ''}
            </summary>
            {locationEvidence.length ? (
              <dl>
                {locationEvidence.map((evidence, index) => (
                  <div key={`${evidence.component}-${evidence.source_type}-${index}`}>
                    <dt>{evidence.component} · {evidence.source_type.replace(/_/g, ' ')}</dt>
                    <dd>{evidence.value}{evidence.quote ? ` — “${evidence.quote}”` : ''}</dd>
                    <a href={evidence.source_url} target="_blank" rel="noopener noreferrer">Open source</a>
                  </div>
                ))}
              </dl>
            ) : <p>No location evidence found on the listing source.</p>}
          </details>
        )}
        {property.verification_notes?.length ? (
          <p className="property-verification-note">
            Could not confirm: {property.verification_notes.join(', ').replace(/_/g, ' ')}.
          </p>
        ) : null}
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
