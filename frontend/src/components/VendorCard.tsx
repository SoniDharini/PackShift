import { ExternalLink, Globe, MapPin, Navigation, Phone } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { materialLabel } from '../i18n/labels.ts'
import type { Vendor } from '../services/vendorApi.ts'
import type { DetailsState } from '../state/VendorContext.tsx'
import { Button } from './ui/Button.tsx'

const linkClass = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-line bg-white px-4 py-2 text-center text-sm font-medium text-forest hover:border-[#C5D1CA]'

export function VendorCard({
  vendor,
  details,
  quotation,
  onShowContact,
}: {
  vendor: Vendor
  details: DetailsState | undefined
  quotation: string
  onShowContact: () => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState<'yes' | 'failed' | null>(null)
  const loaded = details && details !== 'loading' && details !== 'error' ? details : null
  const dial = loaded ? (loaded.phone_international ?? loaded.phone)?.replace(/[^\d+]/g, '') : null
  const status =
    vendor.business_status === 'OPERATIONAL' ? 'open' : vendor.business_status === 'CLOSED_TEMPORARILY' ? 'closedTemporarily' : 'statusUnknown'

  async function copy() {
    try {
      await navigator.clipboard.writeText(quotation)
      setCopied('yes')
    } catch {
      setCopied('failed')
    }
  }

  return (
    <li className="flex min-w-0 flex-col gap-3 rounded-xl border border-line bg-white p-4">
      <div>
        <span className="rounded-full bg-cream px-2.5 py-0.5 text-xs font-semibold text-forest">{t('vendors:card.potential')}</span>
        {/* The business name and address are shown exactly as Google lists them. */}
        <h3 className="mt-2 break-words font-display text-lg font-semibold">{vendor.name}</h3>
        {vendor.address ? (
          <p className="mt-1 flex gap-1.5 break-words text-sm leading-6 text-secondary">
            <MapPin className="mt-1 size-4 shrink-0" aria-hidden="true" />
            {vendor.address}
          </p>
        ) : null}
      </div>
      <ul className="space-y-1 text-sm leading-6">
        <li>{t('vendors:card.distance', { km: vendor.distance_km.toFixed(1) })}</li>
        <li>{t(`vendors:card.${status}`)}</li>
        <li>{t('vendors:card.requirement', { material: materialLabel(vendor.requirement, t) })}</li>
        {loaded?.rating != null && loaded.rating_count ? (
          <li>{t('vendors:card.rating', { rating: loaded.rating.toFixed(1), count: loaded.rating_count })}</li>
        ) : null}
        {loaded?.phone ? <li className="tabular-nums">{loaded.phone}</li> : null}
      </ul>
      <p className="text-xs leading-5 text-secondary">{t('vendors:card.potentialNote')}</p>
      {vendor.attributions.length ? (
        <p className="text-xs text-secondary">
          {vendor.attributions.map((item) => (item.url ? <a key={item.provider} href={item.url} target="_blank" rel="noopener noreferrer" className="mr-2 underline">{item.provider}</a> : <span key={item.provider} className="mr-2">{item.provider}</span>))}
        </p>
      ) : null}

      <div className="mt-auto flex flex-wrap gap-2">
        {!loaded ? (
          <Button variant="secondary" disabled={details === 'loading'} onClick={onShowContact}>
            {details === 'loading' ? t('vendors:card.loadingContact') : t('vendors:card.showContact')}
          </Button>
        ) : null}
        {dial ? (
          <a className={linkClass} href={`tel:${dial}`}><Phone className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.call')}</a>
        ) : null}
        {loaded?.website ? (
          <a className={linkClass} href={loaded.website} target="_blank" rel="noopener noreferrer"><Globe className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.website')}</a>
        ) : null}
        <a className={linkClass} href={vendor.directions_url} target="_blank" rel="noopener noreferrer"><Navigation className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.directions')}</a>
        {vendor.maps_url ? (
          <a className={linkClass} href={vendor.maps_url} target="_blank" rel="noopener noreferrer"><ExternalLink className="size-4 shrink-0" aria-hidden="true" />Google Maps</a>
        ) : null}
        <Button aria-expanded={open} onClick={() => { setOpen(!open); setCopied(null) }}>{open ? t('vendors:quotation.close') : t('vendors:card.quote')}</Button>
      </div>
      {details === 'error' ? <p role="alert" className="text-sm text-danger">{t('vendors:card.contactFailed')}</p> : null}
      {loaded && !loaded.phone && !loaded.website ? <p className="text-sm text-secondary">{t('vendors:card.noContact')}</p> : null}

      {open ? (
        <div className="rounded-lg border border-line bg-cream/60 p-3">
          <h4 className="break-words text-sm font-semibold">{t('vendors:quotation.title', { vendor: vendor.name })}</h4>
          <p className="mt-1 text-xs leading-5 text-secondary">{t('vendors:quotation.note')}</p>
          <textarea
            readOnly
            aria-label={t('vendors:quotation.title', { vendor: vendor.name })}
            value={quotation}
            rows={8}
            className="mt-2 w-full rounded-lg border border-line bg-white p-2 text-sm leading-6"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={() => void copy()}>{copied === 'yes' ? t('vendors:quotation.copied') : t('vendors:quotation.copy')}</Button>
            <a className={linkClass} href={`https://wa.me/?text=${encodeURIComponent(quotation)}`} target="_blank" rel="noopener noreferrer">{t('vendors:quotation.whatsapp')}</a>
            <a className={linkClass} href={`mailto:?subject=${encodeURIComponent(t('vendors:quotation.subject'))}&body=${encodeURIComponent(quotation)}`}>{t('vendors:quotation.email')}</a>
          </div>
          <p aria-live="polite" className="mt-2 text-xs leading-5 text-secondary">
            {copied === 'failed' ? t('vendors:quotation.copyFailed') : t('vendors:quotation.whatsappNote')}
          </p>
        </div>
      ) : null}
    </li>
  )
}
