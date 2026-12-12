import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Localized } from '../components/Localized.tsx'
import { ComparisonTable } from '../components/compare/ComparisonTable.tsx'
import { MaterialBoard } from '../components/compare/MaterialBoard.tsx'
import { AppShell } from '../components/layout/AppShell.tsx'
import { focusInvalidField } from '../components/studio/DirtyNotice.tsx'
import { Button, ButtonLink } from '../components/ui/Button.tsx'
import { Segmented } from '../components/ui/Field.tsx'
import { MaterialSelect } from '../components/ui/MaterialSelect.tsx'
import { lt } from '../i18n/index.ts'
import { materialLabel } from '../i18n/labels.ts'
import { formatDims, formatMoney, formatSaving } from '../lib/format.ts'
import { materialName, materialNameError } from '../lib/studyInputs.ts'
import { fetchRecommendations, type MaterialPreference, type RecommendationOption, type RecommendationResult } from '../services/optimizationService.ts'
import { useDesign } from '../state/DesignContext.tsx'
import type { PackagingDesign } from '../types/packaging.ts'

const PREFERENCES: { value: MaterialPreference; label: string }[] = [
  { value: 'lowest_cost', label: 'prefLowestCost' },
  { value: 'most_sustainable', label: 'prefSustainable' },
  { value: 'balanced', label: 'prefBalanced' },
]

export function OptimisePage() {
  const { t } = useTranslation()
  const { committedDesign: design, comparisons } = useDesign()
  const pageTitle = t('title.material')
  useEffect(() => { document.title = pageTitle }, [pageTitle])
  return (
    <AppShell title={t('nav.material')}>
      <div className="work-page">
        {design ? <MaterialStudy key={`${design.mode}-${design.productName}`} design={design} /> : (
          <section className="work-panel space-y-3">
            <h2 className="font-display text-xl font-semibold">{t('startFirst')}</h2>
            <p className="text-sm leading-6 text-secondary">{t('optimization:material.startIntro')}</p>
            <div className="flex flex-wrap gap-3">
              <ButtonLink to="/studio?flow=create">{t('actions.createPackaging')}</ButtonLink>
              <ButtonLink to="/studio?flow=redesign" variant="secondary">{t('actions.redesignPackaging')}</ButtonLink>
            </div>
          </section>
        )}
        {design ? (
          <details className="work-panel">
            <summary className="cursor-pointer font-semibold">{t('optimization:material.compareBoards')}</summary>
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
  const { t } = useTranslation()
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
      setError(caught instanceof Error ? caught.message : t('optimization:material.unavailable'))
    } finally {
      if (!next.signal.aborted) setLoading(false)
    }
  }

  return (
    <>
      <form className="work-panel" noValidate onSubmit={(event) => { event.preventDefault(); if (!loading) void submit() }}>
        <div className="section-intro">
          <h2>{t('optimization:material.title')}</h2>
          <p>{t('optimization:material.summary', { name: design.productName, size: formatDims(design.internal) })}</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <MaterialSelect id="study-material" label={t(design.existing ? 'optimization:material.currentMaterial' : 'optimization:material.plannedMaterial')} current value={material} materials={materials}
            error={checked && nameError ? lt(nameError) : undefined} onChange={(value) => setMaterial(value)} />
          <div>
            <p className="mb-1.5 text-sm font-medium text-forest">{t('optimization:material.matters')}</p>
            <Segmented label={t('optimization:material.matters')} name="study-goal" columns={3} value={preference} onChange={setPreference} options={PREFERENCES.map((item) => ({ value: item.value, label: t(`optimization:material.${item.label}`) }))} />
          </div>
        </div>
        <Button type="submit" disabled={loading} className="mt-4 w-full sm:w-auto">{loading ? t('optimization:material.finding') : t('optimization:material.find')}</Button>
      </form>

      <div aria-live="polite" className="space-y-6">
        {loading ? <p className="text-sm text-secondary">{t('optimization:material.loading')}</p> : null}
        {!loading && error ? <p role="alert" className="work-panel text-sm text-danger"><Localized text={error} /> {t('detailsKept')}</p> : null}
        {!loading && !error && result ? <Recommendations result={result} changed={changed} currentMaterial={name} /> : null}
      </div>
    </>
  )
}

function heading(result: RecommendationResult) {
  if (result.status === 'live_unavailable' || result.research_status === 'unavailable') return 'optimization:material.headingFailed'
  if (result.status === 'already_suitable' || result.material_optimization?.status === 'already_suitable') return 'optimization:material.headingKeepMaterial'
  if (result.status === 'barrier_retained') return 'optimization:material.headingKeepPackaging'
  if (result.options.length) return 'optimization:material.headingRecommended'
  if (result.status === 'no_candidates' || result.material_optimization?.status === 'no_candidates') return 'optimization:material.headingNoOptions'
  return 'optimization:material.headingNone'
}

function Recommendations({ result, changed, currentMaterial }: { result: RecommendationResult; changed: boolean; currentMaterial: string }) {
  const { t } = useTranslation()
  const material = result.material_optimization
  const failed = result.status === 'live_unavailable' || result.research_status === 'unavailable'
  return (
    <>
      <section className="work-panel">
        <div className="section-intro">
          <h2>{t(heading(result))}</h2>
          <p>{changed ? t('optimization:material.changed') : <Localized text={result.message} />}</p>
        </div>
        {!failed ? (
          <dl className="mt-4 grid gap-4 sm:grid-cols-2">
            <Stat label={t('optimization:material.statCurrent')} value={materialLabel(material?.current_material || currentMaterial, t) || t('optimization:material.notEntered')} />
            <Stat label={t('optimization:material.statRecommended')} value={materialLabel(material?.recommended_material || result.options[0]?.material_name, t) || t('optimization:material.noChange')} />
            <Stat label={t('optimization:material.statCost')} value={material?.estimated_cost == null ? t('optimization:material.notConfirmed') : formatMoney(material.estimated_cost)} />
            <Stat label={t('optimization:material.statProtection')} value={lt(material?.protection_note || result.options[0]?.limitations[0]) || t('optimization:material.noneListed')} />
          </dl>
        ) : null}
        {failed ? <p className="mt-3 text-sm text-secondary">{t('optimization:material.failedNote')}</p> : null}
        {result.options.length ? (
          <ul className="mt-4 grid gap-4 lg:grid-cols-3">
            {result.options.map((option) => <OptionCard key={option.material_id} option={option} />)}
          </ul>
        ) : null}
      </section>
      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">{t('actions.viewDetails')}</summary>
        <div className="mt-4 space-y-4 text-sm leading-6 text-secondary">
          {material?.environmental_advantage ? <p>{t('optimization:material.evidence')} <Localized text={material.environmental_advantage} /></p> : null}
          {result.cost.not_suitable.length ? (
            <div>
              <h3 className="font-semibold text-forest">{t('optimization:material.notSuitable')}</h3>
              <ul className="space-y-1">{result.cost.not_suitable.map((view) => <li key={view.material_id}>{materialLabel(view.material_name, t)}: <Localized text={view.compatibility.reasons[0]} /></li>)}</ul>
            </div>
          ) : null}
          {(result.sources?.length || result.data_sources.length) ? (
            <p>{t('optimization:material.sources', { list: (result.sources?.length ? result.sources : result.data_sources.map((source) => source.url || source.name)).join('; ') })}</p>
          ) : null}
          {result.options.some((option) => option.pricing_basis) ? <p>{t('optimization:material.priceBasis')} <Localized text={result.options.map((option) => option.pricing_basis).filter(Boolean).join(' ')} /></p> : null}
        </div>
      </details>
    </>
  )
}

function OptionCard({ option }: { option: RecommendationOption }) {
  const { t } = useTranslation()
  return (
    <li className="flex min-w-0 flex-col rounded-xl border border-line p-4">
      <div className="flex flex-wrap gap-1.5">
        {option.labels.map((label) => <span key={label} className="rounded-full bg-cream px-2.5 py-0.5 text-xs font-semibold text-forest">{lt(label)}</span>)}
      </div>
      <h3 className="mt-3 font-semibold">{materialLabel(option.material_name, t)}</h3>
      <dl className="mt-2 space-y-1 text-sm">
        <Row label={t('optimization:material.costPerBox')} value={option.unit_cost_inr === null ? t('optimization:material.priceNotConfirmed') : formatMoney(option.unit_cost_inr)} />
        <Row label={t('optimization:material.compared')} value={lt(formatSaving(option.savings, 'per_box_inr'))} />
      </dl>
      {option.environmental_benefit ? <p className="mt-3 text-sm leading-6"><Localized text={option.environmental_benefit} /></p> : null}
      <p className="mt-2 text-sm leading-6 text-secondary"><Localized text={option.explanation} /></p>
      <p className="mt-auto pt-3 text-xs leading-5 text-secondary"><Localized text={option.limitations[0]} /></p>
    </li>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-sm text-secondary">{label}</dt><dd className="mt-1 break-words font-semibold">{value}</dd></div>
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between gap-3"><dt className="text-secondary">{label}</dt><dd className="text-right font-semibold tabular-nums">{value}</dd></div>
}
