export type PropertyListing = {
  title: string
  url: string
  summary: string
  retrieved_at?: string
  verification_status?: 'verified' | 'unverified'
  verification_notes?: string[]
  approx_distance_km?: number | null
  details?: PropertyDetails | null
}

export type PropertyFieldEvidence = {
  source_url: string
  quote: string
}

export type PropertyLocationEvidence = {
  component: 'locality' | 'city' | 'state' | 'pincode'
  value: string
  source_type: 'listing_page' | 'structured_metadata' | 'url' | 'page_text'
  source_url: string
  quote: string
}

export type PropertyLocationProvenance = {
  status: 'missing' | 'url_supported' | 'verified_address' | 'conflicting'
  locality: string
  city: string
  state: string
  pincode: string
  landmarks: string[]
  evidence: PropertyLocationEvidence[]
}

export type PropertyDetails = {
  source_coverage?: 'full' | 'snippet' | null
  verification_status?: 'verified' | 'unverified' | null
  verification_notes?: string[]
  exact_location?: string | null
  location_provenance?: PropertyLocationProvenance | null
  bhk?: string | null
  floor?: string | null
  building_age?: string | null
  transaction_type?: string | null
  price?: string | null
  contact_details?: string | null
  area?: string | null
  parking?: string | null
  balcony?: string | null
  terrace?: string | null
  facing?: string | null
  bathrooms?: string | null
  furnishing?: string | null
  field_evidence?: Record<string, PropertyFieldEvidence>
  approx_distance_km?: number | null
  distance_attribution?: string | null
}

export type SavedProperty = PropertyListing & {
  id: string
  saved_at: string
}

type WishlistPage = {
  data: SavedProperty[]
  meta: {
    limit: number
    offset: number
    has_more: boolean
  }
}

const backendHttpUrl = (import.meta.env.VITE_BACKEND_WS_URL ?? 'ws://127.0.0.1:8000')
  .replace(/^wss:/i, 'https:')
  .replace(/^ws:/i, 'http:')

async function request<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${backendHttpUrl}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })

  if (!response.ok) {
    let message = 'Wishlist request failed. Please try again.'
    try {
      const payload = await response.json() as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
    } catch {
      // Keep the user-facing fallback when the server returns no JSON body.
    }
    throw new Error(message)
  }

  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function canonicalizeListingUrl(value: string): string {
  const url = new URL(value)
  url.hash = ''
  url.hostname = url.hostname.toLowerCase()
  if ((url.protocol === 'https:' && url.port === '443') || (url.protocol === 'http:' && url.port === '80')) {
    url.port = ''
  }
  return url.toString()
}

export async function getWishlistItems(
  token: string,
  limit = 100,
  offset = 0,
): Promise<WishlistPage> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return request<WishlistPage>(`/api/v1/wishlist/items?${query}`, token)
}

export async function saveWishlistItem(
  token: string,
  property: PropertyListing,
): Promise<SavedProperty> {
  const response = await request<{ data: SavedProperty }>(
    '/api/v1/wishlist/items',
    token,
    {
      method: 'POST',
      body: JSON.stringify({
        title: property.title,
        url: property.url,
        summary: property.summary,
        details: property.details
          ? {
              ...property.details,
              verification_status: property.verification_status ?? property.details.verification_status,
              verification_notes: property.verification_notes ?? property.details.verification_notes,
              approx_distance_km: property.approx_distance_km ?? property.details.approx_distance_km,
            }
          : null,
      }),
    },
  )
  return response.data
}

export function removeWishlistItem(token: string, id: string): Promise<void> {
  return request<void>(`/api/v1/wishlist/items/${encodeURIComponent(id)}`, token, {
    method: 'DELETE',
  })
}
