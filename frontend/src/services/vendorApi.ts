import { apiUrl } from './optimiseService.ts'

export type VendorStatus =
  | 'success'
  | 'not_configured'
  | 'request_denied'
  | 'rate_limited'
  | 'timeout'
  | 'unavailable'
  | 'location_not_found'
  | 'location_ambiguous'
  | 'no_results'

/** Failures that happen before the server answers with a status. */
export type VendorFailure = 'network' | 'invalid' | 'unavailable'

export interface Attribution { provider: string; url: string }

export interface Vendor {
  place_id: string
  name: string
  address: string
  business_status: string | null
  maps_url: string | null
  directions_url: string
  distance_km: number
  distance_type: 'straight_line'
  match: 'potential' | 'verified' | 'unsuitable'
  requirement: string
  attributions: Attribution[]
}

export interface LocationMatch { label: string; latitude: number; longitude: number }

export interface VendorSearchResult {
  status: VendorStatus
  search_material: string | null
  packaging_type: string | null
  search_query: string
  radius_km: number
  resolved_location: { label: string | null; latitude: number; longitude: number; source: string } | null
  vendors: Vendor[]
  location_matches: LocationMatch[]
  attribution: string
  fallback_url: string
  larger_radius_km?: number | null
}

export interface VendorDetails {
  status: VendorStatus
  place_id: string
  phone: string | null
  phone_international: string | null
  website: string | null
  rating: number | null
  rating_count: number | null
  attribution: string
  attributions: Attribution[]
}

/** Only the location, the search area and the material name leave the browser. */
export interface VendorSearchRequest {
  location_text?: string
  latitude?: number
  longitude?: number
  location_label?: string
  radius_km: number
  language: 'en' | 'hi'
  material?: string
  packaging_type?: string
}

export class VendorRequestError extends Error {
  failure: VendorFailure
  constructor(failure: VendorFailure) {
    super(failure)
    this.failure = failure
  }
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(apiUrl(path), init)
  } catch (caught) {
    if (caught instanceof DOMException && caught.name === 'AbortError') throw caught
    throw new VendorRequestError('network')
  }
  if (response.status === 422) throw new VendorRequestError('invalid')
  const payload = response.ok ? ((await response.json().catch(() => null)) as T | null) : null
  if (!payload) throw new VendorRequestError('unavailable')
  return payload
}

export async function searchVendors(body: VendorSearchRequest, signal?: AbortSignal) {
  const result = await send<VendorSearchResult>('/api/vendors/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (typeof result.status !== 'string' || !Array.isArray(result.vendors)) throw new VendorRequestError('unavailable')
  return result
}

export async function fetchVendorDetails(placeId: string, language: 'en' | 'hi', signal?: AbortSignal) {
  return send<VendorDetails>(`/api/vendors/details/${encodeURIComponent(placeId)}?language=${language}`, { signal })
}

/** A plain Google Maps search the user can open. It is an outside search, not a PackShift recommendation. */
export function mapsSearchUrl(query: string, place?: string | null) {
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(place ? `${query} near ${place}` : query)}`
}
