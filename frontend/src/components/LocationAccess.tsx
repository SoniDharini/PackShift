import { LocateFixed } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { UserLocation } from '../state/VendorContext.tsx'
import { Button } from './ui/Button.tsx'

type GeoProblem = 'denied' | 'failed' | 'timeout' | 'unsupported' | 'insecure' | 'accuracy'

/**
 * Requests browser geolocation only when the user presses the button.
 * Does not watch or store the location beyond the current search.
 */
export function LocationAccess({
  loading,
  onLocated,
}: {
  loading?: boolean
  onLocated: (location: UserLocation, options?: { highAccuracy?: boolean }) => void
}) {
  const { t } = useTranslation()
  const [locating, setLocating] = useState(false)
  const [problem, setProblem] = useState<GeoProblem | null>(null)
  const [wantAccurate, setWantAccurate] = useState(false)

  function locate(highAccuracy = false) {
    if (locating || loading) return
    if (typeof window !== 'undefined' && !window.isSecureContext && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') {
      setProblem('insecure')
      return
    }
    if (!('geolocation' in navigator)) {
      setProblem('unsupported')
      return
    }
    setLocating(true)
    setProblem(null)
    setWantAccurate(highAccuracy)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocating(false)
        const accuracy = position.coords.accuracy
        if (!Number.isFinite(accuracy) || accuracy > 10000) {
          setProblem('accuracy')
          return
        }
        onLocated(
          {
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
            accuracy_m: accuracy,
          },
          { highAccuracy },
        )
      },
      (error) => {
        setLocating(false)
        if (error.code === error.PERMISSION_DENIED) setProblem('denied')
        else if (error.code === error.TIMEOUT) setProblem('timeout')
        else setProblem('failed')
      },
      { enableHighAccuracy: highAccuracy, timeout: highAccuracy ? 15000 : 10000, maximumAge: 30000 },
    )
  }

  return (
    <div className="space-y-3">
      <p className="text-sm leading-6 text-secondary">{t('vendors:location.prompt')}</p>
      <p className="text-sm font-medium text-forest">{t('vendors:regionNote')}</p>
      <div className="flex flex-wrap gap-2">
        <Button disabled={locating || loading} onClick={() => locate(wantAccurate)}>
          <LocateFixed className="size-4 shrink-0" aria-hidden="true" />
          {locating || loading ? t('vendors:location.locating') : t('vendors:location.useCurrent')}
        </Button>
        {problem === 'accuracy' || problem === 'timeout' || problem === 'failed' ? (
          <Button variant="secondary" disabled={locating || loading} onClick={() => locate(true)}>
            {t('vendors:location.retryAccurate')}
          </Button>
        ) : null}
        {problem && problem !== 'accuracy' ? (
          <Button variant="secondary" disabled={locating || loading} onClick={() => locate(false)}>
            {t('vendors:location.retry')}
          </Button>
        ) : null}
      </div>
      {problem ? <p role="alert" className="text-sm text-danger">{t(`vendors:geo.${problem}`)}</p> : null}
      <p className="text-xs leading-5 text-secondary">{t('vendors:location.privacy')}</p>
    </div>
  )
}
