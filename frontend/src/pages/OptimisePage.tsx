import { useEffect, useRef, useState } from 'react'
import { ComparisonTable } from '../components/compare/ComparisonTable.tsx'
import { MaterialBoard } from '../components/compare/MaterialBoard.tsx'
import { AppShell } from '../components/layout/AppShell.tsx'
import { focusInvalidField } from '../components/studio/DirtyNotice.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { Segmented } from '../components/ui/Field.tsx'
import { MaterialSelect } from '../components/ui/MaterialSelect.tsx'
import { formatDims, formatMoney, formatNumber, formatSaving } from '../lib/format.ts'
import { materialName, materialNameError } from '../lib/studyInputs.ts'
import { fetchRecommendations, type MaterialPreference, type RecommendationOption, type RecommendationResult } from '../services/optimizationService.ts'
import { useDesign } from '../state/DesignContext.tsx'
import type { PackagingDesign } from '../types/packaging.ts'

const PREFERENCES: { value: MaterialPreference; label: string }[] = [
  { value: 'lowest_cost', label: 'Lower Cost' },
  { value: 'most_sustainable', label: 'More Sustainable' },
  { value: 'balanced', label: 'Best Balance' },
]

export function OptimisePage() {
  const { committedDesign: design, comparisons } = useDesign()
  useEffect(() => { document.title = 'Find Sustainable Material — PackShift' }, [])
  return (
    <AppShell title="Material Optimization">
      <div className="work-page">
        {design ? <MaterialStudy key={`${design.mode}-${design.productName}`} design={design} /> : (
          <section className="work-panel space-y-3">
            <h2 className="font-display text-xl font-semibold">Start with a packaging design</h2>
            <p className="text-sm leading-6 text-secondary">Create or redesign a box first so we can compare materials for the space your product needs.</p>
            <div className="flex flex-wrap gap-3">
              <ButtonLink to="/studio?flow=create">Create Packaging</ButtonLink>
              <ButtonLink to="/studio?flow=redesign" variant="secondary">Redesign Packaging</ButtonLink>
            </div>
          </section>
        )}
        {design ? (
          <details className="work-panel">
            <summary className="cursor-pointer font-semibold">Compare and edit board prices</summary>
            <div className="mt-4 min-w-0 space-y-4">
              <MaterialBoard designs={comparisons} />
              <ComparisonTable designs={comparisons} selectedId={design.material.id} />
            </div>
          </details>
        ) : null}
      </div>
    </AppShell>
  )
}

function MaterialStudy({ design }: { design: PackagingDesign }) {
  const { materials, updateCommittedFields } = useDesign()
  const [material, setMaterial] = useState(design.existing?.materialLabel ?? design.material.name)
  const [preference, setPreference] = useState<MaterialPreference>('balanced')
  const [checked, setChecked] = useState(false)
  const [result, setResult] = useState<RecommendationResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [lastRun, setLastRun] = useState<{ material: string; preference: MaterialPreference } | null>(null)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  const name = materialName(material)
  const nameError = materialNameError(name)
  const changed = lastRun !== null && (lastRun.material !== name || lastRun.preference !== preference)

  async function submit() {
    setChecked(true)
    if (nameError) {
      focusInvalidField()
      return
    }
    controller.current?.abort()
    const next = new AbortController()
    controller.current = next
    setLoading(true)
    setError(null)
    if (design.existing) updateCommittedFields({ existingMaterial: name })
    try {
      const body = await fetchRecommendations(design, { currentMaterial: name, preference }, next.signal)
      if (next.signal.aborted) return
      setResult(body)
      setLastRun({ material: name, preference })
    } catch (caught) {
      if (next.signal.aborted) return
      setError(caught instanceof Error ? caught.message : 'The material comparison is unavailable. Please try again.')
    } finally {
      if (!next.signal.aborted) setLoading(false)
    }
  }

  return (
    <>
      <form className="work-panel" noValidate onSubmit={(event) => { event.preventDefault(); if (!loading) void submit() }}>
        <div className="section-intro">
          <h2>Find Sustainable Material</h2>
          <p>{design.productName} needs {formatDims(design.internal)} of space inside. Every option keeps that space.</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <MaterialSelect id="study-material" label={design.existing ? 'Current material' : 'Material you planned'} current value={material} materials={materials}
            error={checked ? nameError : undefined} onChange={(value) => setMaterial(value)} />
          <div>
            <p className="mb-1.5 text-sm font-medium text-forest">What matters most?</p>
            <Segmented label="What matters most?" name="study-goal" columns={3} value={preference} onChange={setPreference} options={PREFERENCES} />
          </div>
        </div>
        <Button type="submit" disabled={loading} className="mt-4 w-full sm:w-auto">{loading ? 'Finding better materials…' : 'Find Better Material'}</Button>
      </form>

      <div aria-live="polite" className="space-y-6">
        {loading ? <p className="text-sm text-secondary">Comparing materials. This may take a moment if the service is waking up.</p> : null}
        {!loading && error ? <p role="alert" className="work-panel text-sm text-danger">{error} Your details are still here.</p> : null}
        {!loading && !error && result ? <Recommendations result={result} changed={changed} /> : null}
      </div>
    </>
  )
}

function Recommendations({ result, changed }: { result: RecommendationResult; changed: boolean }) {
  const pending = [...result.cost.needs_price, ...result.cost.needs_confirmation]
  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{result.status === 'live_unavailable' ? 'Live research is unavailable' : result.status === 'already_sustainable' ? 'Keep your current material' : result.options.length ? 'Recommended materials' : result.status === 'already_lowest_cost' || result.status === 'barrier_retained' ? 'Keep your current packaging' : 'No verified alternative yet'}</h2>
          <p>{changed ? 'Showing the last search. Select Find Better Material to apply your changes.' : result.message}</p>
        </div>
        {result.options.length ? (
          <ul className="grid gap-4 lg:grid-cols-3">
            {result.options.map((option) => <OptionCard key={option.material_id} option={option} />)}
          </ul>
        ) : (
          <div className="space-y-3 text-sm leading-6 text-secondary">
            {result.status === 'live_unavailable' ? <p>Use Find Better Material to try again.</p> : null}
            {result.cost.missing_information.length && result.status !== 'live_unavailable' ? <ul className="list-disc space-y-1 pl-5">{result.cost.missing_information.map((item) => <li key={item}>{item}</li>)}</ul> : null}
            {result.environmental_alternative ? (
              <p>
                {result.environmental_alternative.material_name} is a separate paper-based planning option
                {result.environmental_alternative.unit_cost_inr == null ? '' : ` at ${formatMoney(result.environmental_alternative.unit_cost_inr)} per carton`}.
                {' '}It costs more than the current pack, so it is not a cost saving. Recycled content is not certified.
              </p>
            ) : null}
            {result.planning_note ? <p>{result.planning_note}</p> : null}
            {pending.length ? <p>{formatNumber(pending.length)} material{pending.length === 1 ? '' : 's'} could work but need supplier details first: {pending.slice(0, 4).map((view) => view.material_name).join('; ')}.</p> : null}
            {result.cost.market_benchmarks.length ? <ButtonLink to="/cost" variant="secondary">See Ready-Made Box Prices</ButtonLink> : null}
          </div>
        )}
      </section>
      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">View Details</summary>
        <div className="mt-4 space-y-4 text-sm leading-6 text-secondary">
          <div>
            {result.options.some((option) => option.sustainability_score != null) ? <h3 className="font-semibold text-forest">How the sustainability score works</h3> : null}
            {result.options.some((option) => option.sustainability_score != null) ? <p>{Object.entries(result.material.scoring.weights).map(([key, weight]) => `${result.material.scoring.criteria[key] ?? key} ${Math.round(weight * 100)}%`).join(' · ')}</p> : null}
          </div>
          <ul className="list-disc space-y-1 pl-5">{result.material.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
          {result.cost.not_suitable.length ? (
            <div>
              <h3 className="font-semibold text-forest">Not suitable</h3>
              <ul className="space-y-1">{result.cost.not_suitable.map((view) => <li key={view.material_id}>{view.material_name}: {view.compatibility.reasons[0]}</li>)}</ul>
            </div>
          ) : null}
          {result.warnings.length ? <ul className="list-disc pl-5">{result.warnings.map((item) => <li key={item}>{item}</li>)}</ul> : null}
          {result.data_sources.length ? <p>Data: {result.data_sources.map((source) => source.name).join('; ')}.</p> : null}
          {result.options.some((option) => option.pricing_basis) ? <p>Price basis: {result.options.map((option) => option.pricing_basis).filter(Boolean).join(' ')}</p> : null}
        </div>
      </details>
    </>
  )
}

function OptionCard({ option }: { option: RecommendationOption }) {
  const { board_thickness_mm: thickness, outer_mm: outer } = option.configuration
  return (
    <li className="flex min-w-0 flex-col rounded-xl border border-line p-4">
      <div className="flex flex-wrap gap-1.5">
        {option.labels.map((label) => <span key={label} className="rounded-full bg-cream px-2.5 py-0.5 text-xs font-semibold text-forest">{label}</span>)}
      </div>
      <h3 className="mt-3 font-semibold">{option.material_name}</h3>
      <dl className="mt-2 space-y-1 text-sm">
        <Row label="Cost per box" value={option.unit_cost_inr === null ? 'Price not verified' : formatMoney(option.unit_cost_inr)} />
        <Row label="Compared with now" value={formatSaving(option.savings, 'per_box_inr')} />
        {option.sustainability_score !== null ? <Row label="Sustainability score" value={`${option.sustainability_score.toFixed(1)} / 100`} /> : null}
        {thickness ? <Row label="Board" value={`${formatNumber(thickness)} mm${outer ? `, outside ${formatDims({ l: outer.length, w: outer.width, h: outer.height })}` : ''}`} /> : null}
      </dl>
      {option.environmental_benefit ? <p className="mt-3 text-sm leading-6">{option.environmental_benefit}</p> : null}
      <p className="mt-2 text-sm leading-6 text-secondary">{option.explanation}</p>
      {option.pricing_basis ? <p className="mt-2 text-xs leading-5 text-secondary">{option.pricing_basis}</p> : null}
      <p className="mt-auto pt-3 text-xs leading-5 text-secondary">{option.limitations[0]}</p>
    </li>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between gap-3"><dt className="text-secondary">{label}</dt><dd className="text-right font-semibold tabular-nums">{value}</dd></div>
}
