import type {
  PropertyFieldEvidence,
  PropertyListing,
  PropertyLocationEvidence,
} from './wishlist-api'

const FACT_FIELDS = [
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

type FactField = (typeof FACT_FIELDS)[number][0]

export type PropertyCardFact = {
  field: FactField
  label: string
  value: string
  evidence?: PropertyFieldEvidence
}

export type PropertyCardEvidence = {
  field: string
  quote: string
  sourceUrl: string
}

export type PropertyCardViewData = {
  title?: string
  price?: string
  priceLabel?: string
  status?: string
  facts: PropertyCardFact[]
  evidence: PropertyCardEvidence[]
  locationEvidence: PropertyLocationEvidence[]
}

function displayablePortalValue(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined
  const trimmed = value.trim()
  const normalized = normalizeWords(trimmed)
  if (
    !trimmed ||
    /^(?:(?:price|location|area|property details?)\s+)?not\s+(?:found|available|stated|confirmed|provided|saved|specified)\b.*|^(?:unknown|n\s*a|none|null|undefined|overall)$/i.test(normalized) ||
    /(?:https?:\/\/|www\.|\b(?:pdpid|pppid|propid|propertyid|listingid)\b)/i.test(trimmed)
  ) {
    return undefined
  }
  return trimmed
}

function normalizeWords(value: string): string {
  return value.normalize('NFKD').replace(/[^\p{L}\p{N}]+/gu, ' ').trim().toLowerCase()
}

function isUrlArtifact(value: string, url: string): boolean {
  if (
    /(?:https?:\/\/|www\.|[/\\]|\b(?:pdpid|pppid|propid|propertyid|listingid)\b)/i.test(value)
  ) {
    return true
  }

  let lastPathSegment = ''
  try {
    lastPathSegment = decodeURIComponent(new URL(url).pathname.split('/').filter(Boolean).at(-1) ?? '')
  } catch {
    return true
  }
  if (!lastPathSegment) return false

  const normalizedTitle = normalizeWords(value)
  const normalizedPath = normalizeWords(lastPathSegment.replace(/\.[a-z0-9]{1,5}$/i, ''))
  return normalizedTitle === normalizedPath
}

function isReadablePortalTitle(value: string, url: string): boolean {
  const title = value.trim().replace(/^(?:title|property name|project name)\s*:\s*/i, '')
  if (!title || title.length > 200 || isUrlArtifact(title, url)) return false
  if (/^(?:overall|ready to move|available|located|experience|discover|planning|find|enjoy|this property|this house)\b/i.test(title)) {
    return false
  }
  return true
}

function titleFromSourceExcerpt(
  summary: string,
  url: string,
  rejectedTitle: string,
): string | undefined {
  let sourceText = summary.trim()
  if (rejectedTitle && sourceText.toLowerCase().startsWith(rejectedTitle.toLowerCase())) {
    sourceText = sourceText.slice(rejectedTitle.length).trimStart()
  }

  for (const rawLine of sourceText.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line) continue

    const explicitHeading = /^(?:#{1,6}\s+|(?:title|property name|project name)\s*:\s*)/i.test(line)
    const candidate = line
      .replace(/^#{1,6}\s*/, '')
      .replace(/^(?:title|property name|project name)\s*:\s*/i, '')
      .replace(/\s+(?:\||\u2022)\s+.*$/, '')
      .trim()
    if (isReadablePortalTitle(candidate, url) && (explicitHeading || !/[.!?]/.test(candidate))) {
      return candidate
    }
  }
  return undefined
}

function getDisplayTitle(property: PropertyListing): string | undefined {
  const title = typeof property.title === 'string' ? property.title.trim() : ''
  const summary = typeof property.summary === 'string' ? property.summary : ''
  return titleFromSourceExcerpt(
    summary,
    property.url,
    title && isUrlArtifact(title, property.url) ? title : '',
  ) ??
    (title && isReadablePortalTitle(title, property.url) ? title : undefined)
}

export function getPropertyNarrative(text: string, hasPropertyCards: boolean): string {
  if (!hasPropertyCards) return text
  const duplicateResultsStart = /\n*\s*(?:Here are\s+\d+\s+verified individual listings\b|###\s+Candidates needing verification\b|I found\s+\d+\s+individual candidates\b)/i
  const match = duplicateResultsStart.exec(text)
  return match ? text.slice(0, match.index).trimEnd() : text
}

export function mapPropertyCardData(property: PropertyListing): PropertyCardViewData {
  const details = property.details
  const rawEvidence: unknown = details?.field_evidence
  const evidenceByField =
    typeof rawEvidence === 'object' && rawEvidence !== null
      ? rawEvidence as Record<string, PropertyFieldEvidence>
      : {}
  const facts = FACT_FIELDS.flatMap(([field, label]) => {
    const value = displayablePortalValue(details?.[field as FactField])
    const evidence = evidenceByField[field]
    if (field === 'exact_location' && details?.location_provenance?.status === 'conflicting') {
      return []
    }
    if (!value || (field === 'furnishing' && /^(?:ready to move|under construction)$/i.test(value))) {
      return []
    }
    return [{ field, label, value, ...(isFieldEvidence(evidence) ? { evidence } : {}) }]
  })

  const price = displayablePortalValue(details?.price)
  const transaction = displayablePortalValue(details?.transaction_type)?.toLowerCase() ?? ''
  const priceLabel = transaction.includes('rent')
    ? 'Rent'
    : transaction.includes('sale') || transaction.includes('sell')
      ? 'Asking price'
      : 'Price'
  const explicitStatus = displayablePortalValue(
    details?.property_status ?? details?.status,
  )
  const furnishingStatus = displayablePortalValue(details?.furnishing)
  const status = explicitStatus ?? (
    furnishingStatus && /^(?:ready to move|under construction)$/i.test(furnishingStatus)
      ? furnishingStatus
      : undefined
  )

  const displayedFields = new Set([
    ...facts.map(({ field }) => field),
    ...(price ? ['price'] : []),
    ...(status && !explicitStatus && furnishingStatus ? ['furnishing'] : []),
  ])
  const evidence = Object.entries(evidenceByField).flatMap(([field, item]) => {
    if (
      !displayedFields.has(field) ||
      !isFieldEvidence(item) ||
      /\b(?:pdpid|pppid|propid|propertyid|listingid)\b/i.test(item.quote)
    ) {
      return []
    }
    return [{ field, quote: item.quote.trim(), sourceUrl: item.source_url.trim() }]
  })

  const rawLocationEvidence: unknown = details?.location_provenance?.evidence
  const locationEvidence = Array.isArray(rawLocationEvidence)
    ? rawLocationEvidence.filter(isLocationEvidence)
    : []

  return {
    title: getDisplayTitle(property),
    price,
    priceLabel: price ? priceLabel : undefined,
    status,
    facts,
    evidence,
    locationEvidence,
  }
}

function isFieldEvidence(value: unknown): value is PropertyFieldEvidence {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Partial<PropertyFieldEvidence>
  return Boolean(
    typeof candidate.quote === 'string' && candidate.quote.trim() &&
    typeof candidate.source_url === 'string' && candidate.source_url.trim(),
  )
}

function isLocationEvidence(value: unknown): value is PropertyLocationEvidence {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Partial<PropertyLocationEvidence>
  return Boolean(
    typeof candidate.value === 'string' && candidate.value.trim() &&
    typeof candidate.quote === 'string' && candidate.quote.trim() &&
    !/\b(?:pdpid|pppid|propid|propertyid|listingid)\b/i.test(candidate.quote) &&
    typeof candidate.source_url === 'string' && candidate.source_url.trim(),
  )
}
