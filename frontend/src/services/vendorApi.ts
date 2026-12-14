import { apiUrl } from './optimiseService.ts'

export type VendorStatus =
  | 'success'
  | 'outside_region'
  | 'location_uncertain'
  | 'invalid_location'
  | 'boundary_unavailable'
  | 'directory_unavailable'
  | 'no_results'
  | 'missing_directory'
  | 'invalid_directory'

export type VendorFailure = 'network' | 'invalid' | 'unavailable'

export type Compatibility = 'confirmed' | 'potential'

export interface Vendor {
  id: string
  name: string
  address: string
  industrial_area: string | null
  materials: string[]
  packaging_types: string[]
  capabilities: string[]
  compatibility: Compatibility
  capability_status: string | null
  distance_km: number | null
  distance_type: 'approximate_straight_line' | null
  coordinate_status: string | null
  phone: string | null
  email: string | null
  website: string | null
  directions_url: string
  explanation: string
}

export interface VendorSearchResult {
  status: VendorStatus
  coverage: { region: string; status: string }
  packaging_requirements: {
    product_name: string | null
    material: string | null
    material_id: string | null
    packaging_type: string | null
    quantity: number | null
  }
  vendors: Vendor[]
  result_count: number
  distance_type: string
  message_code: string | null
  fallback_search_url: string | null
  boundary_attribution: string | null
  elapsed_ms?: number
}

export interface VendorSearchRequest {
  latitude: number
  longitude: number
  accuracy_m?: number | null
  language: 'en' | 'hi'
  material?: string
  packaging_type?: string
  quantity?: number
  product_name?: string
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

/** External Google Maps search. No API key. Not a PackShift ranking. */
export function mapsSearchUrl(material: string) {
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${material} packaging manufacturers in Ahmedabad, India`)}`
}
