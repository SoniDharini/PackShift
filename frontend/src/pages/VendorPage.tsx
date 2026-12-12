import { ExternalLink } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell.tsx'
import { LocationInput } from '../components/LocationInput.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { VendorCard } from '../components/VendorCard.tsx'
import { materialLabel } from '../i18n/labels.ts'
import { formatDims, formatNumber } from '../lib/format.ts'
import { buildQuotation } from '../lib/quotation.ts'
import { mapsSearchUrl, type LocationMatch } from '../services/vendorApi.ts'
import { useDesign } from '../state/DesignContext.tsx'
import { useVendors, type Radius } from '../state/VendorContext.tsx'
import type { PackagingDesign } from '../types/packaging.ts'

const PACKAGING_TYPE = 'Regular slotted carton'

export function VendorPage() {
  const { t } = useTranslation()
  const { committedDesign } = useDesign()
  const pageTitle = t('title.vendors')
  useEffect(() => { document.title = pageTitle }, [pageTitle])
  return (
    <AppShell title={t('nav.vendors')}>
      <div className="work-page">
        {committedDesign ? <VendorSearch design={committedDesign} /> : (
          <section className="work-panel space-y-3">
            <h2 className="font-display text-xl font-semibold">{t('startFirst')}</h2>
            <p className="text-sm leading-6 text-secondary">{t('vendors:needDesign')}</p>
            <div className="flex flex-wrap gap-3">
              <ButtonLink to="/studio?flow=create">{t('actions.createPackaging')}</ButtonLink>
              <ButtonLink to="/studio?flow=redesign" variant="secondary">{t('actions.redesignPackaging')}</ButtonLink>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  )
}

function VendorSearch({ design }: { design: PackagingDesign }) {
  const { t } = useTranslation()
  const { generatedAt } = useDesign()
  const vendors = useVendors()
  const { setMaterial } = vendors
  const carried = (useLocation().state as { material?: unknown } | null)?.material
  const [checked, setChecked] = useState(false)

  // The packaging result page passes the material it recommended for this design.
  useEffect(() => {
    if (typeof carried === 'string' && carried.trim()) setMaterial({ name: carried.trim(), designId: generatedAt })
  }, [carried, generatedAt, setMaterial])

  const material = vendors.material?.designId === generatedAt ? vendors.material.name : typeof carried === 'string' && carried.trim() ? carried.trim() : design.material.name
  const shownMaterial = materialLabel(material, t)
  const typed = vendors.locationText.trim()
  const locationError = vendors.point ? undefined : typed.length < 2 ? t('validation:vendors.location') : typed.length > 120 ? t('validation:vendors.locationLong') : undefined
  const result = vendors.result
  const here = t('vendors:location.here')
  const place = result?.resolved_location?.label || (result?.resolved_location ? here : typed || here)

  function run(options: { radius?: Radius; match?: LocationMatch } = {}) {
    void vendors.search({ material, packagingType: PACKAGING_TYPE, ...options })
  }

  function submit() {
    setChecked(true)
    if (locationError) {
      document.getElementById('vendor-location')?.focus()
      return
    }
    run()
  }

  const quotation = buildQuotation(
    {
      productName: design.productName,
      quantity: formatNumber(design.quantity),
      material: shownMaterial,
      inside: formatDims(design.internal),
      outside: formatDims(design.external),
      fragility: design.fragility,
    },
    (key, values) => t(key, values ?? {}),
  )
  const fallback = result?.fallback_url ?? mapsSearchUrl(`${material} packaging manufacturers`, vendors.point ? null : typed)
  const problem = vendors.failure ?? (result && result.status !== 'success' && result.status !== 'location_ambiguous' ? result.status : null)

  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{t('vendors:title')}</h2>
          <p>{t('vendors:intro')}</p>
        </div>
        <h3 className="mt-4 text-sm font-semibold">{t('vendors:summary.title')}</h3>
        <dl className="mt-2 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label={t('vendors:summary.product')} value={design.productName} />
          <Stat label={t('vendors:summary.material')} value={shownMaterial} />
          <Stat label={t('vendors:summary.size')} value={t('vendors:summary.sizeValue', { inside: formatDims(design.internal), outside: formatDims(design.external) })} />
          <Stat label={t('vendors:summary.quantity')} value={t('vendors:summary.boxes', { count: formatNumber(design.quantity) })} />
        </dl>
      </section>

      <form className="work-panel" noValidate onSubmit={(event) => { event.preventDefault(); if (!vendors.loading) submit() }}>
        <div className="section-intro"><h2>{t('vendors:location.title')}</h2></div>
        <LocationInput
          text={vendors.locationText}
          point={vendors.point}
          radius={vendors.radius}
          error={checked ? locationError : undefined}
          disabled={vendors.loading}
          onText={vendors.setLocationText}
          onPoint={vendors.setPoint}
          onRadius={vendors.setRadius}
        />
        <Button type="submit" disabled={vendors.loading} className="mt-4 w-full sm:w-auto">{vendors.loading ? t('vendors:finding') : t('vendors:find')}</Button>
      </form>

      <div aria-live="polite" className="space-y-6">
        {vendors.loading ? <p className="text-sm text-secondary">{t('vendors:finding')}</p> : null}

        {!vendors.loading && result?.status === 'location_ambiguous' ? (
          <section className="work-panel">
            <div className="section-intro">
              <h2>{t('vendors:matchesTitle')}</h2>
              <p>{t('vendors:status.location_ambiguous')}</p>
            </div>
            <ul className="mt-3 flex flex-col gap-2">
              {result.location_matches.map((match) => (
                <li key={`${match.latitude},${match.longitude}`}>
                  <Button variant="secondary" className="w-full justify-start text-left sm:w-auto" onClick={() => run({ match })}>{match.label}</Button>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {!vendors.loading && problem ? (
          <section className="work-panel space-y-3">
            <p role="alert" className="text-sm leading-6 text-danger">
              {t(`vendors:status.${problem}`, { km: result?.radius_km ?? vendors.radius, place })} {t('detailsKept')}
            </p>
            {result?.status === 'no_results' && result.larger_radius_km ? (
              <Button variant="secondary" onClick={() => run({ radius: result.larger_radius_km as Radius, ...(result.resolved_location?.label ? { match: { label: result.resolved_location.label, latitude: result.resolved_location.latitude, longitude: result.resolved_location.longitude } } : {}) })}>
                {t('vendors:widen', { km: result.larger_radius_km })}
              </Button>
            ) : null}
            <div>
              <a className="inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-deep underline" href={fallback} target="_blank" rel="noopener noreferrer">
                <ExternalLink className="size-4 shrink-0" aria-hidden="true" />{t('vendors:fallback.action')}
              </a>
              <p className="mt-1 text-xs leading-5 text-secondary">{t('vendors:fallback.note')}</p>
            </div>
          </section>
        ) : null}

        {!vendors.loading && !vendors.failure && result?.status === 'success' ? (
          <section className="work-panel">
            <div className="section-intro">
              <h2>{t('vendors:results.title', { place })}</h2>
              <p>{t('vendors:results.searched', { query: result.search_query, km: result.radius_km })}</p>
            </div>
            <ul className="mt-4 grid gap-4 lg:grid-cols-2">
              {result.vendors.slice(0, 5).map((vendor) => (
                <VendorCard key={vendor.place_id} vendor={vendor} details={vendors.details[vendor.place_id]} quotation={quotation} onShowContact={() => void vendors.loadDetails(vendor.place_id)} />
              ))}
            </ul>
            <p className="mt-4 text-xs text-secondary">{t('vendors:results.attribution')} <span translate="no" className="font-semibold">{result.attribution}</span></p>
          </section>
        ) : null}
      </div>
    </>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-sm text-secondary">{label}</dt><dd className="mt-1 break-words font-semibold">{value}</dd></div>
}
