import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { currentLanguage } from '../i18n/index.ts'
import { searchVendors, VendorRequestError, type VendorFailure, type VendorSearchResult } from '../services/vendorApi.ts'

export interface CarriedMaterial { name: string; designId: string }
export interface UserLocation { latitude: number; longitude: number; accuracy_m: number }

interface SearchOptions {
  material: string
  packagingType: string
  quantity: number
  productName: string
  location: UserLocation
}

interface VendorContextValue {
  material: CarriedMaterial | null
  result: VendorSearchResult | null
  failure: VendorFailure | null
  loading: boolean
  lastLocation: UserLocation | null
  setMaterial: (value: CarriedMaterial | null) => void
  search: (options: SearchOptions) => Promise<void>
}

const VendorContext = createContext<VendorContextValue | null>(null)

/** Keeps vendor results across navigation and language changes. Listings stay in memory only. */
export function VendorProvider({ children }: { children: ReactNode }) {
  const [material, setMaterial] = useState<CarriedMaterial | null>(null)
  const [result, setResult] = useState<VendorSearchResult | null>(null)
  const [failure, setFailure] = useState<VendorFailure | null>(null)
  const [loading, setLoading] = useState(false)
  const [lastLocation, setLastLocation] = useState<UserLocation | null>(null)
  const busy = useRef(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  const search = useCallback(async (options: SearchOptions) => {
    if (busy.current) return
    busy.current = true
    const next = new AbortController()
    controller.current = next
    setLoading(true)
    setFailure(null)
    setLastLocation(options.location)
    try {
      const body = await searchVendors(
        {
          latitude: options.location.latitude,
          longitude: options.location.longitude,
          accuracy_m: options.location.accuracy_m,
          language: currentLanguage(),
          material: options.material.slice(0, 80),
          packaging_type: options.packagingType,
          quantity: options.quantity,
          product_name: options.productName.slice(0, 120),
        },
        next.signal,
      )
      if (next.signal.aborted) return
      setResult(body)
    } catch (caught) {
      if (next.signal.aborted) return
      setResult(null)
      setFailure(caught instanceof VendorRequestError ? caught.failure : 'unavailable')
    } finally {
      busy.current = false
      if (!next.signal.aborted) setLoading(false)
    }
  }, [])

  const value = useMemo(
    () => ({ material, result, failure, loading, lastLocation, setMaterial, search }),
    [material, result, failure, loading, lastLocation, search],
  )
  return <VendorContext.Provider value={value}>{children}</VendorContext.Provider>
}

export function useVendors() {
  const value = useContext(VendorContext)
  if (!value) throw new Error('useVendors must be used within VendorProvider')
  return value
}
