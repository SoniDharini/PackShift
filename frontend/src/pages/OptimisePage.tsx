import { useEffect, useRef, useState } from 'react'
import { ComparisonTable } from '../components/compare/ComparisonTable.tsx'
import { MaterialBoard } from '../components/compare/MaterialBoard.tsx'
import { AppShell } from '../components/layout/AppShell.tsx'
import { focusInvalidField } from '../components/studio/DirtyNotice.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { Segmented } from '../components/ui/Field.tsx'
import { MaterialSelect } from '../components/ui/MaterialSelect.tsx'
import { formatDims, formatMoney, formatSaving } from '../lib/format.ts'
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
        {loading ? <p className="text-sm text-secondary">Searching live packaging sources. This usually takes under 20 seconds.</p> : null}
        {!loading && error ? <p role="alert" className="work-panel text-sm text-danger">{error} Your details are still here.</p> : null}
        {!loading && !error && result ? <Recommendations result={result} changed={changed} currentMaterial={name} /> : null}
      </div>
    </>
  )
}

function displayedOptions(result: RecommendationResult): RecommendationOption[] {
  if (result.options?.length) return result.options
  return result.environmental_alternative ? [result.environmental_alternative] : []
}

function heading(result: RecommendationResult) {
  const options = displayedOptions(result)
  if (result.status === 'live_unavailable' && !options.length) return 'Live research is unavailable'
  if (result.status === 'already_suitable' || result.material_optimization?.status === 'already_suitable') return 'Keep your current material'
  if (result.status === 'barrier_retained') return 'Keep your current packaging'
  if (result.status === 'already_lowest_cost' && !options.length) return 'No lower-cost material found'
  if (options.length) return 'Recommended materials'
  if (result.status === 'no_candidates' || result.material_optimization?.status === 'no_candidates') return 'The search found no options this time'
  return 'No better material established'
}

function Recommendations({ result, changed, currentMaterial }: { result: RecommendationResult; changed: boolean; currentMaterial: string }) {
  const material = result.material_optimization
  const options = displayedOptions(result)
  const best = options[0]
  const estimated = material?.estimated_cost ?? best?.unit_cost_inr
  const failed = result.status === 'live_unavailable' && !options.length
  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{heading(result)}</h2>
          <p>{changed ? 'Showing the last search. Select Find Better Material to apply your changes.' : result.message}</p>
        </div>
        {!failed ? (
          <dl className="mt-4 grid gap-4 sm:grid-cols-2">
            <Stat label="Current material" value={material?.current_material || currentMaterial || 'Not entered'} />
            <Stat label="Recommended material" value={material?.recommended_material || best?.material_name || 'No change'} />
            <Stat label="Estimated cost" value={estimated == null ? 'Not confirmed' : formatMoney(estimated)} />
            <Stat label="Protection note" value={material?.protection_note || best?.limitations?.[0] || 'None listed'} />
          </dl>
        ) : null}
        {failed ? <p className="mt-3 text-sm text-secondary">Try again in a moment. Your carton design is unchanged.</p> : null}
        {options.length ? (
          <ul className="mt-4 grid gap-4 lg:grid-cols-3">
            {options.map((option) => <OptionCard key={option.material_id} option={option} />)}
          </ul>
        ) : null}
      </section>
      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">View Details</summary>
        <div className="mt-4 space-y-4 text-sm leading-6 text-secondary">
          {material?.environmental_advantage || best?.environmental_benefit ? <p>Environmental evidence: {material?.environmental_advantage || best?.environmental_benefit}</p> : null}
          {result.cost?.not_suitable?.length ? (
            <div>
              <h3 className="font-semibold text-forest">Not suitable</h3>
              <ul className="space-y-1">{result.cost.not_suitable.map((view) => <li key={view.material_id}>{view.material_name}: {view.compatibility.reasons[0]}</li>)}</ul>
            </div>
          ) : null}
          {(result.sources?.length || result.data_sources?.length) ? (
            <p>Sources: {(result.sources?.length ? result.sources : result.data_sources.map((source) => source.url || source.name)).join('; ')}.</p>
          ) : null}
          {options.some((option) => option.pricing_basis) ? <p>Price basis: {options.map((option) => option.pricing_basis).filter(Boolean).join(' ')}</p> : null}
        </div>
      </details>
    </>
  )
}

function OptionCard({ option }: { option: RecommendationOption }) {
  return (
    <li className="flex min-w-0 flex-col rounded-xl border border-line p-4">
      <div className="flex flex-wrap gap-1.5">
        {option.labels.map((label) => <span key={label} className="rounded-full bg-cream px-2.5 py-0.5 text-xs font-semibold text-forest">{label}</span>)}
      </div>
      <h3 className="mt-3 font-semibold">{option.material_name}</h3>
      <dl className="mt-2 space-y-1 text-sm">
        <Row label="Cost per box" value={option.unit_cost_inr === null ? 'Price not confirmed' : formatMoney(option.unit_cost_inr)} />
        <Row label="Compared with now" value={formatSaving(option.savings, 'per_box_inr')} />
      </dl>
      {option.environmental_benefit ? <p className="mt-3 text-sm leading-6">{option.environmental_benefit}</p> : null}
      <p className="mt-2 text-sm leading-6 text-secondary">{option.explanation}</p>
      <p className="mt-auto pt-3 text-xs leading-5 text-secondary">{option.limitations[0]}</p>
    </li>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-sm text-secondary">{label}</dt><dd className="mt-1 break-words font-semibold">{value}</dd></div>
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between gap-3"><dt className="text-secondary">{label}</dt><dd className="text-right font-semibold tabular-nums">{value}</dd></div>
}
