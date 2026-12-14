import { AlertCircle, ArrowLeft } from 'lucide-react'
import { evaluatePackaging } from '../../lib/evaluatePackaging.ts'
import { formatArea, formatBlank, formatDims, formatLitres, formatMoney, formatNumber, formatPct, formatSaving } from '../../lib/format.ts'
import type { AutoResult } from '../../services/optimizationService.ts'
import { useDesign } from '../../state/DesignContext.tsx'
import { BeforeAfter } from '../compare/BeforeAfter.tsx'
import { WhyDesign } from '../compare/WhyDesign.tsx'
import { Button, ButtonLink } from '../ui/Button.tsx'
import { DesignCanvas } from './DesignCanvas.tsx'

export function SpecPanel({ onEdit, recommendation = null }: { onEdit: () => void; recommendation?: AutoResult | null }) {
  const { committedDesign: design, comparisons } = useDesign()
  if (!design) return null
  const advice = evaluatePackaging(design, comparisons)
  const warning = advice.dimensionStatus === 'UNDERSIZED' || advice.dimensionStatus === 'INSUFFICIENT_INFORMATION'
  const existing = design.existing
  const keep = recommendation?.decision === 'keep_existing' && existing
  const boardAlt = keep ? recommendation?.alternative : null
  const altOuter = boardAlt?.outer_mm
  const recommendedSize = keep ? (advice.existingOuter ?? existing.size) : advice.proposedOuter
  const recommendedUnit = (keep
    ? (recommendation?.recommended_material?.unit_cost_inr ?? existing.unitCost)
    : (recommendation?.recommended_material?.unit_cost_inr ?? design.unitCost)) ?? design.unitCost
  const recommendedOrder = (keep
    ? (recommendation?.recommended_material?.order_cost_inr ?? existing.unitCost * design.quantity)
    : (recommendation?.recommended_material?.order_cost_inr ?? design.orderCost)) ?? design.orderCost
  const recommendedMaterial = keep
    ? (existing.materialLabel || recommendation?.recommended_material?.material_name)
    : (recommendation?.recommended_material?.material_name ?? design.material.name)
  const unitChange = keep ? 0 : advice.cost.perUnitDifference
  const details = [
    ['Inside size', formatDims(design.internal)],
    ['Outside size', formatDims(design.external)],
    ['Box style', design.structure],
    ['Cardboard thickness', `${formatNumber(design.thickness)} mm`],
    ['Flat layout', formatBlank(design.blankLength, design.blankWidth)],
    ['Cardboard per box', formatArea(design.blankAreaM2)],
    ['Inside volume', formatLitres(design.internalVolume)],
    ['Outside volume', formatLitres(design.externalVolume)],
    ['Unused space inside', formatPct(design.emptySpacePct)],
    ['Product placement', 'Centered, in the orientation entered'],
  ]

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl">
          <p className="text-sm font-medium text-secondary">{design.productName}</p>
          <h2 className="mt-1 font-display text-2xl font-semibold sm:text-3xl">Your Packaging Design Is Ready</h2>
          <p className="mt-2 text-sm leading-6 text-secondary">
            {recommendation?.decision === 'research_unavailable' ? recommendation.message : keep ? <><strong className="font-semibold text-forest">Keep your existing packaging.</strong> {recommendation?.message}</> : existing ? <><strong className="font-semibold text-forest">{advice.headline}.</strong> {advice.why}</> : 'This box is sized for your product and the extra space you entered.'}
          </p>
        </div>
        <Button variant="secondary" onClick={onEdit}><ArrowLeft className="size-4" aria-hidden="true" /> Edit Details</Button>
      </header>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <section className="work-panel lg:col-start-2 lg:row-start-1">
          <h3 className="text-sm font-medium text-secondary">Recommended packaging size</h3>
          <p className="mt-1 break-words font-display text-2xl font-semibold tabular-nums">{formatDims(recommendedSize)}</p>
          <p className="mt-1 text-sm text-secondary">Outside size, including the box walls</p>
          <dl className="mt-4 divide-y divide-line">
            {[
              ['Inside space', formatDims(design.internal)],
              ['Recommended material', recommendedMaterial ?? design.material.name],
              ['Extra space per side', `${formatNumber(design.clearance)} mm`],
              ['Estimated cost per box', formatMoney(recommendedUnit)],
              ['Number of boxes', formatNumber(design.quantity)],
              ['Estimated total', formatMoney(recommendedOrder)],
            ].map(([label, value]) => <ResultRow key={label} label={label} value={value} />)}
          </dl>
        </section>
        <section className="min-w-0 overflow-hidden rounded-xl border border-line lg:col-start-1 lg:row-start-1" aria-label="Packaging preview">
          <DesignCanvas committed />
        </section>
      </div>
      {existing ? (
        <section className="work-panel">
          <div className="section-intro"><h2>Current box vs. recommendation</h2></div>
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <ResultRow label={`Current box (${advice.existingOuter ? 'outside' : 'as measured'})`} value={formatDims(advice.existingOuter ?? existing.size)} />
            <ResultRow label="Recommended (outside)" value={formatDims(recommendedSize)} />
            <ResultRow label="Outside volume difference" value={keep ? 'No change (kept for cost)' : advice.volumeChangePercent === null ? 'Outside size not known' : advice.volumeValue} />
            <ResultRow label="Estimated cost difference per box" value={unitChange === null ? 'Not available' : unitChange === 0 ? 'No change' : `${formatMoney(Math.abs(unitChange))} ${unitChange < 0 ? 'less' : 'more'}`} />
          </dl>
          {altOuter ? (
            <p className="mt-3 text-sm leading-6 text-secondary">
              If you switched to {boardAlt?.material_name}: outside about {formatDims({ l: altOuter.length, w: altOuter.width, h: altOuter.height })}
              {boardAlt?.unit_cost_inr != null ? ` at ${formatMoney(boardAlt.unit_cost_inr)} per carton (planning rate)` : ''}.
            </p>
          ) : null}
          <p className="mt-4 text-sm leading-6 text-secondary">{keep ? recommendation?.explanation : advice.recommendation}</p>
        </section>
      ) : null}
      {recommendation ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <section className="work-panel">
            <div className="section-intro"><h2>Cost Optimization</h2><p>{recommendation.message}</p></div>
            <dl className="grid gap-3 sm:grid-cols-2">
              <ResultRow label="Current cost per carton" value={recommendation.current_unit_cost_inr == null ? 'Not entered' : formatMoney(recommendation.current_unit_cost_inr)} />
              <ResultRow label="Recommended cost per carton" value={recommendedUnit == null ? 'Not available' : formatMoney(recommendedUnit)} />
            </dl>
            {recommendation.savings ? <p className="mt-3 text-sm font-semibold">{formatSaving(recommendation.savings, 'per_box_inr')} · {formatSaving(recommendation.savings, 'total_inr')} for this order</p> : null}
            {recommendation.extra_cost && recommendation.alternative ? (
              <p className="mt-3 text-sm leading-6 text-secondary">
                {recommendation.alternative.material_name} is a separate planning estimate at {formatMoney(recommendation.alternative.unit_cost_inr ?? 0)} per carton.
                That is {formatSaving(recommendation.extra_cost, 'per_box_inr')} · {formatSaving(recommendation.extra_cost, 'total_inr')} for this order, so it is not the cost recommendation.
              </p>
            ) : null}
          </section>
          <section className="work-panel">
            <div className="section-intro">
              <h2>Material Recommendation</h2>
              <p>{keep && boardAlt ? `Keep ${recommendedMaterial} for cost` : (recommendedMaterial ?? 'No material could be confirmed.')}</p>
            </div>
            <p className="text-sm leading-6 text-secondary">
              {existing ? `Current material: ${existing.materialLabel}. ` : ''}
              {recommendation.material_reason ?? recommendation.explanation}
            </p>
            {keep && boardAlt ? (
              <dl className="mt-3 grid gap-3 sm:grid-cols-2">
                <ResultRow label="Paper-based alternative" value={boardAlt.material_name} />
                <ResultRow label="Alternative planning cost" value={boardAlt.unit_cost_inr == null ? 'Not confirmed' : formatMoney(boardAlt.unit_cost_inr)} />
              </dl>
            ) : null}
            <div className="mt-4 flex flex-wrap gap-2">
              <ButtonLink to="/cost" variant="secondary">Open cost comparison</ButtonLink>
              <ButtonLink to="/optimise" variant="secondary">Open material comparison</ButtonLink>
            </div>
          </section>
        </div>
      ) : null}
      <div className={`flex items-start gap-2 rounded-lg border p-3 text-sm leading-6 ${warning || design.fragility === 'high' ? 'border-amber/40 bg-amber/10' : 'border-line bg-white'}`}>
        <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>These are planning estimates, not supplier quotes or manufacturing specifications. {design.fragility === 'high' ? 'Test cushioning and protection before shipping this fragile product.' : 'Shipping protection has not been tested.'}</p>
      </div>
      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">View Technical Details</summary>
        <div className="mt-4 space-y-5">
          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {details.map(([label, value]) => <ResultRow key={label} label={label} value={value} />)}
          </dl>
          {existing ? <BeforeAfter design={design} /> : null}
          <WhyDesign design={design} />
        </div>
      </details>
      <div className="flex flex-wrap gap-3">
        <ButtonLink to="/cost" variant="secondary">Reduce Packaging Cost</ButtonLink>
        <ButtonLink to="/optimise" variant="secondary">Find Sustainable Material</ButtonLink>
      </div>
    </div>
  )
}

function ResultRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 py-2">
      <dt className="text-sm text-secondary">{label}</dt>
      <dd className="mt-0.5 break-words text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  )
}
