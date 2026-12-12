import { LocateFixed } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { DevicePoint, Radius } from '../state/VendorContext.tsx'
import { Button } from './ui/Button.tsx'
import { Field, Segmented } from './ui/Field.tsx'

const RADII: Radius[] = [10, 25, 50]
type GeoProblem = 'denied' | 'failed' | 'unsupported'

/** A typed place or, only when the user presses the button, the device location. */
export function LocationInput({
  text,
  point,
  radius,
  error,
  disabled,
  onText,
  onPoint,
  onRadius,
}: {
  text: string
  point: DevicePoint | null
  radius: Radius
  error?: string
  disabled?: boolean
  onText: (value: string) => void
  onPoint: (value: DevicePoint | null) => void
  onRadius: (value: Radius) => void
}) {
  const { t } = useTranslation()
  const [locating, setLocating] = useState(false)
  const [problem, setProblem] = useState<GeoProblem | null>(null)

  function locate() {
    if (locating) return
    if (!('geolocation' in navigator)) {
      setProblem('unsupported')
      return
    }
    setLocating(true)
    setProblem(null)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocating(false)
        onPoint({ latitude: position.coords.latitude, longitude: position.coords.longitude })
      },
      (failure) => {
        setLocating(false)
        onPoint(null)
        setProblem(failure.code === failure.PERMISSION_DENIED ? 'denied' : 'failed')
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 },
    )
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {point ? (
          <div className="rounded-lg border border-line bg-cream/60 p-3 text-sm leading-6">
            <p className="font-medium text-forest">{t('vendors:location.usingCurrent')}</p>
            <button type="button" className="font-semibold text-emerald-deep underline" onClick={() => onPoint(null)}>
              {t('vendors:location.typeInstead')}
            </button>
          </div>
        ) : (
          <Field
            label={t('vendors:location.label')}
            name="vendor-location"
            placeholder={t('vendors:location.placeholder')}
            value={text}
            onChange={(value) => { setProblem(null); onText(value) }}
            error={error}
          />
        )}
        <div>
          <p className="mb-1.5 text-sm font-medium text-forest">{t('vendors:location.radius')}</p>
          <Segmented
            label={t('vendors:location.radius')}
            name="vendor-radius"
            columns={3}
            value={String(radius)}
            onChange={(value) => onRadius(Number(value) as Radius)}
            options={RADII.map((km) => ({ value: String(km), label: t('vendors:location.radiusOption', { km }) }))}
          />
        </div>
      </div>
      {point ? null : (
        <Button variant="secondary" disabled={locating || disabled} onClick={locate}>
          <LocateFixed className="size-4 shrink-0" aria-hidden="true" />
          {locating ? t('vendors:location.locating') : t('vendors:location.useCurrent')}
        </Button>
      )}
      {problem ? <p role="alert" className="text-sm text-danger">{t(`vendors:geo.${problem}`)}</p> : null}
      <p className="text-xs leading-5 text-secondary">{t('vendors:location.privacy')}</p>
    </div>
  )
}
