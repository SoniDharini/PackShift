import { useEffect, useRef, useState } from 'react'
import { AppShell } from '../components/layout/AppShell.tsx'
import { focusInvalidField } from '../components/studio/DirtyNotice.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { Field } from '../components/ui/Field.tsx'
import { formatDims, formatMoney, formatNumber, formatSaving as savingText } from '../lib/format.ts'
import { fetchCostOptimization, type Benchmark, type CostResult, type MaterialView } from '../services/optimizationService.ts'
import { useDesign } from '../state/DesignContext.tsx'
import type { PackagingDesign } from '../types/packaging.ts'

export function CostPage() {
  const { committedDesign } = useDesign()
  useEffect(() => { document.title = 'Reduce Packaging Cost — PackShift' }, [])
  return (
    <AppShell title="Cost Optimization">
      <div className="work-page">
        {committedDesign ? <CostStudy key={`${committedDesign.mode}-${committedDesign.productName}`} design={committedDesign} /> : (
          <section className="work-panel space-y-3">
            <h2 className="font-display text-xl font-semibold">Start with a packaging design</h2>
            <p className="text-sm text-secondary">Generate a design first so we can use its size to compare costs.</p>
            <ButtonLink to="/studio?flow=create">Create Packaging</ButtonLink>
          </section>
        )}
      </div>
    </AppShell>
  )
}

const MONEY = /^\d+(\.\d+)?$/

function CostStudy({ design }: { design: PackagingDesign }) {
  const { updateCommittedFields } = useDesign()
  const [price, setPrice] = useState(design.existing ? String(design.existing.unitCost) : '')
  const [quantity, setQuantity] = useState(String(design.quantity))
  const [checked, setChecked] = useState(false)
  const [result, setResult] = useState<CostResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  const priceError = price.trim() && (!MONEY.test(price.trim()) || Number(price) <= 0 || Number(price) > 100000) ? 'Enter a cost above ₹0 and up to ₹100,000, or leave it empty.' : undefined
  const quantityError = !/^\d+$/.test(quantity.trim()) || Number(quantity) < 1 || Number(quantity) > 100000 ? 'Enter a whole number from 1 to 100,000.' : undefined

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
      setError(caught instanceof Error ? caught.message : 'The cost comparison is unavailable. Please try again.')
    } finally {
      if (!next.signal.aborted) setLoading(false)
    }
  }

  return (
    <>
      <form className="work-panel" noValidate onSubmit={(event) => { event.preventDefault(); if (!loading) void submit() }}>
        <div className="section-intro">
          <h2>Reduce Packaging Cost</h2>
          <p>{design.productName} · {formatDims(design.internal)} inside · same size for every material</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Current cost per box (optional)" name="cost-baseline" unit="₹" placeholder="25" value={price} onChange={setPrice} error={checked ? priceError : undefined} />
          <Field label="Number of boxes" name="cost-quantity" inputMode="numeric" value={quantity} onChange={setQuantity} error={checked ? quantityError : undefined} />
        </div>
        <Button type="submit" disabled={loading} className="mt-4 w-full sm:w-auto">{loading ? 'Finding the lowest cost…' : 'Find Lowest Cost'}</Button>
      </form>

      <div aria-live="polite" className="space-y-6">
        {loading ? <p className="text-sm text-secondary">Comparing materials. This may take a moment if the service is waking up.</p> : null}
        {!loading && error ? <p role="alert" className="work-panel text-sm text-danger">{error} Your details are still here.</p> : null}
        {!loading && !error && result ? <CostResultView result={result} quantity={Number(quantity)} /> : null}
      </div>
    </>
  )
}

function CostResultView({ result, quantity }: { result: CostResult; quantity: number }) {
  const best = result.recommendation
  const kept = result.savings?.direction === 'increase'
  const pending = [...result.needs_price, ...result.needs_confirmation].slice(0, 4)
  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{kept ? 'No lower-cost suitable alternative was found' : best ? 'Lowest-cost suitable material' : 'No cost recommendation yet'}</h2>
          <p>{result.message}</p>
        </div>
        {best ? (
          <>
            <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Stat label={result.baseline?.type === 'current_supplier_cost' ? 'Current cost per box' : 'Estimated current cost'} value={result.baseline ? formatMoney(result.baseline.cost_per_box_inr) : 'Not entered'} />
              <Stat label={kept ? 'Alternative estimate per box' : 'Recommended cost per box'} value={best.unit_cost_inr === null ? '—' : formatMoney(best.unit_cost_inr)} />
              <Stat label="Difference per box" value={savingText(result.savings, 'per_box_inr')} />
              <Stat label={`Difference for ${formatNumber(quantity)} boxes`} value={savingText(result.savings, 'total_inr')} />
            </dl>
            <div className="mt-4 rounded-lg border border-line p-3 text-sm leading-6">
              <p className="font-semibold">{best.material_name}</p>
              <p className="text-secondary">{configuration(best)}</p>
              {best.explanation ? <p className="mt-1 text-secondary">{best.explanation}</p> : null}
              <p className="mt-1 text-secondary">Price basis: {best.cost.pricing_basis}. {result.pricing_note}</p>
            </div>
            {result.baseline?.type === 'estimated_selected_material' ? <p className="mt-3 text-xs leading-5 text-secondary">{result.baseline.label}</p> : null}
          </>
        ) : null}
        {result.missing_information.length ? (
          <div className="mt-4">
            <h3 className="text-sm font-semibold">What we still need</h3>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-sm leading-6 text-secondary">{result.missing_information.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        ) : null}
      </section>

      {result.alternatives.length || pending.length ? (
        <section className="work-panel">
          <div className="section-intro"><h2>Other materials</h2></div>
          <ul className="divide-y divide-line border-y border-line">
            {[...result.alternatives, ...pending].map((view) => <MaterialRow key={view.material_id} view={view} />)}
          </ul>
        </section>
      ) : null}

      {result.market_benchmarks.length ? <Benchmarks items={result.market_benchmarks} /> : null}

      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">View Cost Details</summary>
        <div className="mt-4 space-y-5 text-sm leading-6">
          {best?.cost.breakdown ? <Breakdown view={best} /> : null}
          {result.not_suitable.length ? (
            <div>
              <h3 className="font-semibold">Not suitable</h3>
              <ul className="mt-1 space-y-1 text-secondary">
                {result.not_suitable.map((view) => <li key={view.material_id}><span className="font-medium text-forest">{view.material_name}</span>: {view.compatibility.reasons[0]}</li>)}
              </ul>
            </div>
          ) : null}
          <p className="text-secondary">Carton: {result.packaging.carton_type}. Inside {formatAxis(result.packaging.internal_mm)}, flat sheet {result.packaging.sheet_area_m2.toFixed(4)} m² per box.</p>
          {best?.source ? <p className="text-secondary">Source: {best.source}</p> : null}
          {result.warnings.length ? <ul className="list-disc pl-5 text-secondary">{result.warnings.map((item) => <li key={item}>{item}</li>)}</ul> : null}
          {result.data_sources.length ? (
            <div>
              <h3 className="font-semibold">Data sources</h3>
              <ul className="mt-1 space-y-1 text-secondary">{result.data_sources.map((source) => <li key={source.name}>{source.name}{source.use ? ` — ${source.use}` : ''}{source.licence ? ` (${source.licence})` : ''}</li>)}</ul>
            </div>
          ) : null}
        </div>
      </details>
    </>
  )
}

function MaterialRow({ view }: { view: MaterialView }) {
  const price = view.unit_cost_inr === null ? (view.cost.status === 'below_minimum_order' ? view.cost.message : 'Needs supplier price') : `${formatMoney(view.unit_cost_inr)} per box`
  return (
    <li className="py-3 text-sm">
      <div className="flex flex-wrap justify-between gap-2">
        <p className="font-semibold">{view.material_name}{view.is_current ? ' (current)' : ''}</p>
        <p className="font-semibold tabular-nums">{price}</p>
      </div>
      <p className="mt-0.5 leading-6 text-secondary">{view.compatibility.label}{view.compatibility.status === 'unverified' && view.compatibility.reasons[0] ? `: ${view.compatibility.reasons[0]}` : ''}</p>
    </li>
  )
}

function Benchmarks({ items }: { items: Benchmark[] }) {
  return (
    <section className="work-panel">
      <div className="section-intro">
        <h2>Similar ready-made boxes</h2>
        <p>Online prices for stock boxes that fit the inside size. A price guide only: strength is not listed and sizes may be outside sizes.</p>
      </div>
      <ul className="divide-y divide-line border-y border-line">
        {items.map((item) => (
          <li key={`${item.product_name}-${item.pack_quantity}`} className="py-3 text-sm">
            <div className="flex flex-wrap justify-between gap-2">
              <p className="min-w-0 font-semibold">{item.ply ? `${item.ply}-ply box` : 'Box'}, {formatAxis(item.size_mm)}</p>
              <p className="font-semibold tabular-nums">{formatMoney(item.price_per_box_inr)} per box</p>
            </div>
            <p className="mt-0.5 leading-6 text-secondary">
              In packs of {formatNumber(item.pack_quantity)} · {formatNumber(item.extra_space_percent)}% more space than needed · {item.price_note}
              {item.source_url ? <> · <a className="underline" href={item.source_url} target="_blank" rel="noreferrer">Source</a></> : null}
            </p>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-secondary">{items[0]?.source}</p>
    </section>
  )
}

function Breakdown({ view }: { view: MaterialView }) {
  const parts = view.cost.breakdown ?? {}
  const rows: [string, unknown][] = [
    ['Board weight per box', view.cost.material_weight_kg == null ? null : `${(view.cost.material_weight_kg * 1000).toFixed(1)} g`],
    ['Board', money(parts.material_cost_inr)],
    ['Wastage', money(parts.wastage_cost_inr)],
    ['Conversion', money(parts.conversion_cost_inr)],
    ['Printing', money(parts.printing_cost_inr)],
    ['Adhesive', money(parts.adhesive_cost_inr)],
    ['Setup per box', money(parts.setup_cost_per_box_inr)],
    ['Quantity discount', parts.discount_inr ? `−${money(parts.discount_inr)}` : null],
    ['Quoted price per box', money(parts.quoted_price_per_box_inr)],
  ]
  return (
    <div>
      <h3 className="font-semibold">How {view.material_name} is priced</h3>
      <dl className="mt-1 grid gap-x-6 sm:grid-cols-2">
        {rows.filter(([, value]) => value).map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3 border-b border-line py-1.5"><dt className="text-secondary">{label}</dt><dd className="tabular-nums">{String(value)}</dd></div>
        ))}
      </dl>
      {view.cost.not_included?.length ? <p className="mt-2 text-secondary">Not included: {view.cost.not_included.join('; ')}</p> : null}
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

function configuration(view: MaterialView) {
  const { board_thickness_mm: thickness, outer_mm: outer, ply } = view.configuration
  return [ply ? `${ply}-ply` : null, thickness ? `${formatNumber(thickness)} mm board` : null, outer ? `outside ${formatAxis(outer)}` : null].filter(Boolean).join(' · ')
}