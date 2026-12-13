import { Globe, Mail, Navigation, Phone } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Vendor } from '../services/vendorApi.ts'
import { Button } from './ui/Button.tsx'

const linkClass = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-line bg-white px-4 py-2 text-center text-sm font-medium text-forest hover:border-[#C5D1CA]'

export function VendorCard({ vendor, quotation }: { vendor: Vendor; quotation: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState<'yes' | 'failed' | null>(null)
  const dial = vendor.phone?.replace(/[^\d+]/g, '') || null
  const confirmed = vendor.compatibility === 'confirmed'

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
        <span className="rounded-full bg-cream px-2.5 py-0.5 text-xs font-semibold text-forest">
          {t(confirmed ? 'vendors:card.confirmed' : 'vendors:card.potential')}
        </span>
        <h3 className="mt-2 break-words font-display text-lg font-semibold">{vendor.name}</h3>
        {vendor.address ? <p className="mt-1 break-words text-sm leading-6 text-secondary">{vendor.address}</p> : null}
        {vendor.industrial_area ? <p className="text-xs text-secondary">{t('vendors:card.area', { area: vendor.industrial_area })}</p> : null}
      </div>
      <ul className="space-y-1 text-sm leading-6">
        <li>
          {vendor.distance_km == null
            ? t('vendors:card.distanceUnknown')
            : t('vendors:card.distance', { km: vendor.distance_km.toFixed(1) })}
        </li>
        {vendor.materials.length ? <li className="text-secondary">{vendor.materials.map((item) => item.replaceAll('_', ' ')).join(' · ')}</li> : null}
      </ul>
      <p className="text-sm leading-6 text-secondary">{vendor.explanation}</p>
      <p className="text-xs leading-5 text-secondary">{t(confirmed ? 'vendors:card.confirmedNote' : 'vendors:card.potentialNote')}</p>

      <div className="mt-auto flex flex-wrap gap-2">
        {dial ? (
          <a className={linkClass} href={`tel:${dial}`}><Phone className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.call')}</a>
        ) : null}
        {vendor.website ? (
          <a className={linkClass} href={vendor.website} target="_blank" rel="noopener noreferrer"><Globe className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.website')}</a>
        ) : null}
        {vendor.email ? (
          <a className={linkClass} href={`mailto:${vendor.email}`}><Mail className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.email')}</a>
        ) : null}
        <a className={linkClass} href={vendor.directions_url} target="_blank" rel="noopener noreferrer"><Navigation className="size-4 shrink-0" aria-hidden="true" />{t('vendors:card.directions')}</a>
        <Button aria-expanded={open} onClick={() => { setOpen(!open); setCopied(null) }}>
          {open ? t('vendors:quotation.close') : t('vendors:card.quote')}
        </Button>
      </div>

      {open ? (
        <div className="rounded-lg border border-line bg-cream/60 p-3">
          <h4 className="break-words text-sm font-semibold">{t('vendors:quotation.title', { vendor: vendor.name })}</h4>
          <p className="mt-1 text-xs leading-5 text-secondary">{t('vendors:quotation.note')}</p>
          <textarea readOnly aria-label={t('vendors:quotation.title', { vendor: vendor.name })} value={quotation} rows={8} className="mt-2 w-full rounded-lg border border-line bg-white p-2 text-sm leading-6" />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={() => void copy()}>{copied === 'yes' ? t('vendors:quotation.copied') : t('vendors:quotation.copy')}</Button>
            <a className={linkClass} href={`https://wa.me/?text=${encodeURIComponent(quotation)}`} target="_blank" rel="noopener noreferrer">{t('vendors:quotation.whatsapp')}</a>
            <a className={linkClass} href={`mailto:${vendor.email ? encodeURIComponent(vendor.email) : ''}?subject=${encodeURIComponent(t('vendors:quotation.subject'))}&body=${encodeURIComponent(quotation)}`}>{t('vendors:quotation.email')}</a>
          </div>
          <p aria-live="polite" className="mt-2 text-xs leading-5 text-secondary">
            {copied === 'failed' ? t('vendors:quotation.copyFailed') : t('vendors:quotation.whatsappNote')}
          </p>
        </div>
      ) : null}
    </li>
  )
}
