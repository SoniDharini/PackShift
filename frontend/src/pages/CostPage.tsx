import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Localized } from '../components/Localized.tsx'
import { AppShell } from '../components/layout/AppShell.tsx'
import { focusInvalidField } from '../components/studio/DirtyNotice.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { Field } from '../components/ui/Field.tsx'
import { lt } from '../i18n/index.ts'
import { materialLabel } from '../i18n/labels.ts'
import { formatDims, formatMoney, formatNumber, formatSaving as savingText } from '../lib/format.ts'
import { fetchCostOptimization, type CostResult, type MaterialView } from '../services/optimizationService.ts'
import { useDesign } from '../state/DesignContext.tsx'
import type { PackagingDesign } from '../types/packaging.ts'

export function CostPage() {
  const { t } = useTranslation()
  const { committedDesign } = useDesign()
  const pageTitle = t('title.cost')
  useEffect(() => { document.title = pageTitle }, [pageTitle])
  return (
    <AppShell title={t('nav.cost')}>
      <div className="work-page">
        {committedDesign ? <CostStudy key={`${committedDesign.mode}-${committedDesign.productName}`} design={committedDesign} /> : (
          <section className="work-panel space-y-3">
            <h2 className="font-display text-xl font-semibold">{t('startFirst')}</h2>
            <p className="text-sm text-secondary">{t('optimization:cost.startIntro')}</p>
            <ButtonLink to="/studio?flow=create">{t('actions.createPackaging')}</ButtonLink>
          </section>
        )}
      </div>
    </AppShell>
  )
}

const MONEY = /^\d+(\.\d+)?$/

function CostStudy({ design }: { design: PackagingDesign }) {
  const { t } = useTranslation()
  const { updateCommittedFields } = useDesign()
  const [price, setPrice] = useState(design.existing ? String(design.existing.unitCost) : '')
  const [quantity, setQuantity] = useState(String(design.quantity))
  const [checked, setChecked] = useState(false)
  const [result, setResult] = useState<CostResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  const priceError = price.trim() && (!MONEY.test(price.trim()) || Number(price) <= 0 || Number(price) > 100000) ? t('validation:cost.price') : undefined
  const quantityError = !/^\d+$/.test(quantity.trim()) || Number(quantity) < 1 || Number(quantity) > 100000 ? t('validation:cost.quantity') : undefined

  async function submit() {
    setChecked(true)
    if (priceError || quantityError) {
      focusInvalidField()
      return
    }
    controller.current?.abort()
    const next = new AbortController()
    controller.current = next
    setLoading(true)
    setError(null)
    updateCommittedFields({ quantity: quantity.trim(), ...(design.existing && price.trim() ? { existingUnitCost: price.trim() } : {}) })
    try {
      const body = await fetchCostOptimization(design, {
        currentCost: price.trim() ? Number(price) : null,
        quantity: Number(quantity),
      }, next.signal)
      if (next.signal.aborted) return
      setResult(body)
    } catch (caught) {
      if (next.signal.aborted) return
      setError(caught instanceof Error ? caught.message : t('optimization:cost.unavailable'))
    } finally {
      if (!next.signal.aborted) setLoading(false)
    }
  }

  return (
    <>
      <form className="work-panel" noValidate onSubmit={(event) => { event.preventDefault(); if (!loading) void submit() }}>
        <div className="section-intro">
          <h2>{t('optimization:cost.title')}</h2>
          <p>{t('optimization:cost.summary', { name: design.productName, size: formatDims(design.internal) })}</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t('optimization:cost.currentOptional')} name="cost-baseline" unit="₹" placeholder="25" value={price} onChange={setPrice} error={checked ? priceError : undefined} />
          <Field label={t('optimization:cost.quantity')} name="cost-quantity" inputMode="numeric" value={quantity} onChange={setQuantity} error={checked ? quantityError : undefined} />
        </div>
        <Button type="submit" disabled={loading} className="mt-4 w-full sm:w-auto">{loading ? t('optimization:cost.finding') : t('optimization:cost.find')}</Button>
      </form>

      <div aria-live="polite" className="space-y-6">
        {loading ? <p className="text-sm text-secondary">{t('optimization:cost.loading')}</p> : null}
        {!loading && error ? <p role="alert" className="work-panel text-sm text-danger"><Localized text={error} /> {t('detailsKept')}</p> : null}
        {!loading && !error && result ? <CostResultView result={result} quantity={Number(quantity)} /> : null}
      </div>
    </>
  )
}

function CostResultView({ result, quantity }: { result: CostResult; quantity: number }) {
  const { t } = useTranslation()
  const best = result.recommendation
  const decision = result.cost_optimization
  const failed = result.status === 'live_unavailable' || result.research_status === 'unavailable'
  const saved = Boolean(result.savings && result.savings.direction === 'decrease')
  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{t(failed ? 'optimization:cost.headingFailed' : saved ? 'optimization:cost.headingSaved' : best ? 'optimization:cost.headingCompare' : 'optimization:cost.headingNone')}</h2>
          <p><Localized text={result.message} /></p>
        </div>
        <dl className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label={t('optimization:cost.statCurrent')} value={result.baseline ? formatMoney(result.baseline.cost_per_box_inr) : decision?.current_cost != null ? formatMoney(decision.current_cost) : t('optimization:cost.notEntered')} />
          <Stat label={t('optimization:cost.statOptimized')} value={best?.unit_cost_inr != null ? formatMoney(best.unit_cost_inr) : decision?.recommended_cost != null ? formatMoney(decision.recommended_cost) : t('optimization:cost.notConfirmed')} />
          <Stat label={t('optimization:cost.statPerCarton')} value={saved ? lt(savingText(result.savings, 'per_box_inr')) : t('optimization:cost.noneEstablished')} />
          <Stat label={t('optimization:cost.statTotal', { count: formatNumber(quantity) })} value={saved ? lt(savingText(result.savings, 'total_inr')) : t('optimization:cost.noneEstablished')} />
        </dl>
        {best ? (
          <div className="mt-4 rounded-lg border border-line p-3 text-sm leading-6">
            <p className="font-semibold">{materialLabel(best.material_name, t)}</p>
            {best.explanation ? <p className="mt-1 text-secondary"><Localized text={best.explanation} /></p> : null}
          </div>
        ) : null}
        {failed ? <p className="mt-3 text-sm text-secondary">{t('optimization:cost.failedNote')}</p> : null}
      </section>

      {result.alternatives.length ? (
        <section className="work-panel">
          <div className="section-intro"><h2>{t('optimization:cost.other')}</h2></div>
          <ul className="divide-y divide-line border-y border-line">
            {result.alternatives.map((view) => <MaterialRow key={view.material_id} view={view} />)}
          </ul>
        </section>
      ) : null}

      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">{t('optimization:cost.details')}</summary>
        <div className="mt-4 space-y-5 text-sm leading-6">
          {best?.cost.breakdown ? <Breakdown view={best} /> : null}
          {result.not_suitable.length ? (
            <div>
              <h3 className="font-semibold">{t('optimization:cost.notSuitable')}</h3>
              <ul className="mt-1 space-y-1 text-secondary">
                {result.not_suitable.map((view) => <li key={view.material_id}><span className="font-medium text-forest">{materialLabel(view.material_name, t)}</span>: <Localized text={view.compatibility.reasons[0]} /></li>)}
              </ul>
            </div>
          ) : null}
          <p className="text-secondary">{t('optimization:cost.carton', { type: lt(result.packaging.carton_type), size: formatAxis(result.packaging.internal_mm), area: result.packaging.sheet_area_m2.toFixed(4) })}</p>
          {best?.source ? <p className="text-secondary">{t('optimization:cost.source', { source: lt(best.source) })}</p> : null}
          {result.warnings.length ? <ul className="list-disc pl-5 text-secondary">{result.warnings.map((item) => <li key={item}><Localized text={item} /></li>)}</ul> : null}
          {result.data_sources.length ? (
            <div>
              <h3 className="font-semibold">{t('optimization:cost.dataSources')}</h3>
              <ul className="mt-1 space-y-1 text-secondary">{result.data_sources.map((source) => <li key={source.name}>{source.name}{source.use ? ` — ${lt(source.use)}` : ''}{source.licence ? ` (${source.licence})` : ''}</li>)}</ul>
            </div>
          ) : null}
        </div>
      </details>
    </>
  )
}

function MaterialRow({ view }: { view: MaterialView }) {
  const { t } = useTranslation()
  const price = view.unit_cost_inr === null ? (view.cost.status === 'below_minimum_order' ? lt(view.cost.message) : t('optimization:cost.priceNotConfirmed')) : t('optimization:cost.perBox', { price: formatMoney(view.unit_cost_inr) })
  return (
    <li className="py-3 text-sm">
      <div className="flex flex-wrap justify-between gap-2">
        <p className="font-semibold">{materialLabel(view.material_name, t)}{view.is_current ? ` ${t('optimization:cost.current')}` : ''}</p>
        <p className="font-semibold tabular-nums">{price}</p>
      </div>
      <p className="mt-0.5 leading-6 text-secondary">{lt(view.compatibility.label)}{view.compatibility.status === 'unverified' && view.compatibility.reasons[0] ? `: ${lt(view.compatibility.reasons[0])}` : ''}</p>
    </li>
  )
}

function Breakdown({ view }: { view: MaterialView }) {
  const { t } = useTranslation()
  const parts = view.cost.breakdown ?? {}
  const rows: [string, unknown][] = [
    [t('optimization:cost.rowWeight'), view.cost.material_weight_kg == null ? null : `${(view.cost.material_weight_kg * 1000).toFixed(1)} g`],
    [t('optimization:cost.rowBoard'), money(parts.material_cost_inr)],
    [t('optimization:cost.rowWastage'), money(parts.wastage_cost_inr)],
    [t('optimization:cost.rowConversion'), money(parts.conversion_cost_inr)],
    [t('optimization:cost.rowPrinting'), money(parts.printing_cost_inr)],
    [t('optimization:cost.rowAdhesive'), money(parts.adhesive_cost_inr)],
    [t('optimization:cost.rowSetup'), money(parts.setup_cost_per_box_inr)],
    [t('optimization:cost.rowDiscount'), parts.discount_inr ? `−${money(parts.discount_inr)}` : null],
    [t('optimization:cost.rowQuoted'), money(parts.quoted_price_per_box_inr)],
  ]
  return (
    <div>
      <h3 className="font-semibold">{t('optimization:cost.breakdownTitle', { name: materialLabel(view.material_name, t) })}</h3>
      <dl className="mt-1 grid gap-x-6 sm:grid-cols-2">
        {rows.filter(([, value]) => value).map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3 border-b border-line py-1.5"><dt className="text-secondary">{label}</dt><dd className="tabular-nums">{String(value)}</dd></div>
        ))}
      </dl>
      {view.cost.not_included?.length ? <p className="mt-2 text-secondary">{t('optimization:cost.notIncluded', { items: view.cost.not_included.map((item) => lt(item)).join('; ') })}</p> : null}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-sm text-secondary">{label}</dt><dd className="mt-1 break-words font-semibold tabular-nums">{value}</dd></div>
}

function money(value: unknown) {
  return typeof value === 'number' ? formatMoney(value) : null
}

function formatAxis(size: { length: number; width: number; height: number }) {
  return formatDims({ l: size.length, w: size.width, h: size.height })
}
