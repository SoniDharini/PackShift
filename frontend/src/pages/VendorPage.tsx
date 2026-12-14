import { ExternalLink } from 'lucide-react'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell.tsx'
import { LocationAccess } from '../components/LocationAccess.tsx'
import { ButtonLink } from '../components/ui/Button.tsx'
import { VendorCard } from '../components/VendorCard.tsx'
import { materialLabel } from '../i18n/labels.ts'
import { formatDims, formatNumber } from '../lib/format.ts'
import { buildQuotation } from '../lib/quotation.ts'
import { mapsSearchUrl } from '../services/vendorApi.ts'
import { useDesign } from '../state/DesignContext.tsx'
import { useVendors, type UserLocation } from '../state/VendorContext.tsx'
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

  useEffect(() => {
    if (typeof carried === 'string' && carried.trim()) setMaterial({ name: carried.trim(), designId: generatedAt })
  }, [carried, generatedAt, setMaterial])

  const material = vendors.material?.designId === generatedAt ? vendors.material.name : typeof carried === 'string' && carried.trim() ? carried.trim() : design.material.name
  const shownMaterial = materialLabel(material, t)
  const result = vendors.result
  const fallback = result?.fallback_search_url ?? mapsSearchUrl(material)
  const problem = vendors.failure ?? (result && result.status !== 'success' ? (result.message_code ?? result.status) : null)

  function run(location: UserLocation) {
    void vendors.search({
      material,
      packagingType: PACKAGING_TYPE,
      quantity: design.quantity,
      productName: design.productName,
      location,
    })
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

  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{t('vendors:title')}</h2>
          <p>{t('vendors:intro')}</p>
        </div>
        <h3 className="mt-4 text-sm font-semibold">{t('vendors:summary.title')}</h3>
        <dl className="mt-2 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Stat label={t('vendors:summary.product')} value={design.productName} />
          <Stat label={t('vendors:summary.material')} value={shownMaterial} />
          <Stat label={t('vendors:summary.type')} value={t('vendors:summary.typeValue')} />
          <Stat label={t('vendors:summary.size')} value={t('vendors:summary.sizeValue', { inside: formatDims(design.internal), outside: formatDims(design.external) })} />
          <Stat label={t('vendors:summary.quantity')} value={t('vendors:summary.boxes', { count: formatNumber(design.quantity) })} />
        </dl>
      </section>

      <section className="work-panel">
        <div className="section-intro"><h2>{t('vendors:location.title')}</h2></div>
        <LocationAccess loading={vendors.loading} onLocated={run} />
      </section>

      <div aria-live="polite" className="space-y-6">
        {vendors.loading ? <p className="text-sm text-secondary">{t('vendors:finding')}</p> : null}

        {!vendors.loading && problem ? (
          <section className="work-panel space-y-3">
            <p role="alert" className="text-sm leading-6 text-danger">
              {t(`vendors:status.${problem}`, { defaultValue: t('vendors:status.unavailable') })} {t('detailsKept')}
            </p>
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
              <h2>{t('vendors:results.title')}</h2>
              <p>{t('vendors:results.intro')}</p>
            </div>
            <ul className="mt-4 grid gap-4 lg:grid-cols-2">
              {result.vendors.slice(0, 5).map((vendor) => (
                <VendorCard key={vendor.id} vendor={vendor} quotation={quotation} />
              ))}
            </ul>
            {result.boundary_attribution ? (
              <p className="mt-4 text-xs text-secondary">{t('vendors:results.attribution')} {result.boundary_attribution}</p>
            ) : null}
          </section>
        ) : null}
      </div>
    </>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-sm text-secondary">{label}</dt><dd className="mt-1 break-words font-semibold">{value}</dd></div>
}
