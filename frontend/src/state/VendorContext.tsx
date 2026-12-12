import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { currentLanguage } from '../i18n/index.ts'
import {
  fetchVendorDetails,
  searchVendors,
  VendorRequestError,
  type LocationMatch,
  type VendorDetails,
  type VendorFailure,
  type VendorSearchResult,
} from '../services/vendorApi.ts'

export type Radius = 10 | 25 | 50
export type DetailsState = VendorDetails | 'loading' | 'error'
export interface DevicePoint { latitude: number; longitude: number }
/** A recommended material and the design (by its generation time) it was recommended for. */
export interface CarriedMaterial { name: string; designId: string }

interface SearchOptions {
  material: string
  packagingType: string
  radius?: Radius
  match?: LocationMatch
}

interface VendorContextValue {
  locationText: string
  radius: Radius
  point: DevicePoint | null
  /** Material carried over from the packaging result page, when the user came from there. */
  material: CarriedMaterial | null
  result: VendorSearchResult | null
  failure: VendorFailure | null
  loading: boolean
  details: Record<string, DetailsState>
  setLocationText: (value: string) => void
  setRadius: (value: Radius) => void
  setPoint: (value: DevicePoint | null) => void
  setMaterial: (value: CarriedMaterial | null) => void
  search: (options: SearchOptions) => Promise<void>
  loadDetails: (placeId: string) => Promise<void>
}

const VendorContext = createContext<VendorContextValue | null>(null)

/**
 * Keeps the vendor search across page changes and language changes.
 * It lives in memory only: listings are never written to storage.
 */
export function VendorProvider({ children }: { children: ReactNode }) {
  const [locationText, setLocationText] = useState('')
  const [radius, setRadius] = useState<Radius>(25)
  const [point, setPoint] = useState<DevicePoint | null>(null)
  const [material, setMaterial] = useState<CarriedMaterial | null>(null)
  const [result, setResult] = useState<VendorSearchResult | null>(null)
  const [failure, setFailure] = useState<VendorFailure | null>(null)
  const [loading, setLoading] = useState(false)
  const [details, setDetails] = useState<Record<string, DetailsState>>({})
  const busy = useRef(false)
  const controller = useRef<AbortController | null>(null)
  const detailsRef = useRef(details)
  useEffect(() => { detailsRef.current = details }, [details])
  useEffect(() => () => controller.current?.abort(), [])

  const search = useCallback(
    async (options: SearchOptions) => {
      // One search at a time: a second press while one is running does nothing.
      if (busy.current) return
      busy.current = true
      const next = new AbortController()
      controller.current = next
      const area = options.radius ?? radius
      const place = options.match ?? null
      setLoading(true)
      setFailure(null)
      try {
        const body = await searchVendors(
          {
            ...(place
              ? { latitude: place.latitude, longitude: place.longitude, location_label: place.label }
              : point
                ? { latitude: point.latitude, longitude: point.longitude }
                : { location_text: locationText.trim() }),
            radius_km: area,
            language: currentLanguage(),
            material: options.material.slice(0, 80),
            packaging_type: options.packagingType,
          },
          next.signal,
        )
        if (next.signal.aborted) return
        setResult(body)
        if (options.radius) setRadius(options.radius)
        if (place) setLocationText(place.label.slice(0, 120))
      } catch (caught) {
        if (next.signal.aborted) return
        setResult(null)
        setFailure(caught instanceof VendorRequestError ? caught.failure : 'unavailable')
      } finally {
        busy.current = false
        if (!next.signal.aborted) setLoading(false)
      }
    },
    [locationText, point, radius],
  )

  const loadDetails = useCallback(async (placeId: string) => {
    const known = detailsRef.current[placeId]
    if (known && known !== 'error') return
    setDetails((current) => ({ ...current, [placeId]: 'loading' }))
    try {
      const body = await fetchVendorDetails(placeId, currentLanguage())
      setDetails((current) => ({ ...current, [placeId]: body.status === 'success' ? body : 'error' }))
    } catch {
      setDetails((current) => ({ ...current, [placeId]: 'error' }))
    }
  }, [])

  const value = useMemo<VendorContextValue>(
    () => ({ locationText, radius, point, material, result, failure, loading, details, setLocationText, setRadius, setPoint, setMaterial, search, loadDetails }),
    [locationText, radius, point, material, result, failure, loading, details, search, loadDetails],
  )
  return <VendorContext.Provider value={value}>{children}</VendorContext.Provider>
}

export function useVendors() {
  const value = useContext(VendorContext)
  if (!value) throw new Error('useVendors must be used within VendorProvider')
  return value
}
