import { useEffect, useRef, useState } from 'react'
import { AppShell } from '../components/layout/AppShell.tsx'
import { focusInvalidField } from '../components/studio/DirtyNotice.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { Field } from '../components/ui/Field.tsx'
import { formatDims, formatMoney, formatNumber, formatSaving as savingText } from '../lib/format.ts'
import { fetchCostOptimization, type CostResult, type MaterialView } from '../services/optimizationService.ts'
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
    setResult(null)
    try {
      const body = await fetchCostOptimization(design, {
        currentMaterial: design.existing?.materialLabel || design.material.name,
        currentCost: price.trim() ? Number(price) : null,
        quantity: Number(quantity),
      }, next.signal)
      if (next.signal.aborted) return
      setResult(body)
      updateCommittedFields({ quantity: quantity.trim(), ...(design.existing && price.trim() ? { existingUnitCost: price.trim() } : {}) })
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') return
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
  const decision = result.cost_optimization
  const failed = result.status === 'live_unavailable' && !best && !(result.alternatives?.length)
  const saved = Boolean(result.savings && result.savings.direction === 'decrease')
  const dearer = result.status === 'already_lowest_cost' || Boolean(result.savings && result.savings.direction === 'increase')
  const heading = failed
    ? 'Live research is unavailable'
    : saved
      ? 'Lower-cost option found'
      : dearer
        ? 'Current pack already lower cost'
        : best
          ? 'Lowest suitable board estimate'
          : 'No priced option established'
  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{heading}</h2>
          <p>{result.message}</p>
        </div>
        <dl className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Current cost per box" value={result.baseline ? formatMoney(result.baseline.cost_per_box_inr) : decision?.current_cost != null ? formatMoney(decision.current_cost) : 'Not entered'} />
          <Stat label={dearer ? 'Lowest board estimate' : 'Estimated optimized cost'} value={best?.unit_cost_inr != null ? formatMoney(best.unit_cost_inr) : decision?.recommended_cost != null ? formatMoney(decision.recommended_cost) : 'Not confirmed'} />
          <Stat label="Difference per carton" value={result.savings ? savingText(result.savings, 'per_box_inr') : 'Enter your current cost to compare'} />
          <Stat label={`Difference for ${formatNumber(quantity)} boxes`} value={result.savings ? savingText(result.savings, 'total_inr') : 'Enter your current cost to compare'} />
        </dl>
        {best ? (
          <div className="mt-4 rounded-lg border border-line p-3 text-sm leading-6">
            <p className="font-semibold">{best.material_name}</p>
            {best.explanation ? <p className="mt-1 text-secondary">{best.explanation}</p> : null}
            {dearer ? <p className="mt-1 text-secondary">Keep your current packaging for cost. The board above is only the lowest suitable planning estimate among catalogue options.</p> : null}
          </div>
        ) : null}
        {failed ? <p className="mt-3 text-sm text-secondary">Try again in a moment. Your current cost is shown above as recorded, not as a new optimized price.</p> : null}
      </section>

      {result.alternatives.length ? (
        <section className="work-panel">
          <div className="section-intro"><h2>Other priced options</h2></div>
          <ul className="divide-y divide-line border-y border-line">
            {result.alternatives.map((view) => <MaterialRow key={view.material_id} view={view} />)}
          </ul>
        </section>
      ) : null}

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
  const price = view.unit_cost_inr === null ? (view.cost.status === 'below_minimum_order' ? view.cost.message : 'Price not confirmed') : `${formatMoney(view.unit_cost_inr)} per box`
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
