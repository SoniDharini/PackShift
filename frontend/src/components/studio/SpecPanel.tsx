import { AlertCircle, ArrowLeft, MapPin } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { lt } from '../../i18n/index.ts'
import { materialLabel } from '../../i18n/labels.ts'
import { evaluatePackaging } from '../../lib/evaluatePackaging.ts'
import { formatArea, formatBlank, formatDims, formatLitres, formatMoney, formatNumber, formatPct, formatSaving } from '../../lib/format.ts'
import type { AutoResult } from '../../services/optimizationService.ts'
import { useDesign } from '../../state/DesignContext.tsx'
import { BeforeAfter } from '../compare/BeforeAfter.tsx'
import { WhyDesign } from '../compare/WhyDesign.tsx'
import { Localized } from '../Localized.tsx'
import { Button, ButtonLink } from '../ui/Button.tsx'
import { DesignCanvas } from './DesignCanvas.tsx'

export function SpecPanel({ onEdit, recommendation = null }: { onEdit: () => void; recommendation?: AutoResult | null }) {
  const { t } = useTranslation()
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
  const shownMaterial = materialLabel(recommendedMaterial ?? design.material.name, t)
  const unitChange = keep ? 0 : advice.cost.perUnitDifference
  const details = [
    [t('packaging:result.insideSize'), formatDims(design.internal)],
    [t('packaging:result.outsideSize'), formatDims(design.external)],
    [t('packaging:result.boxStyle'), lt(design.structure)],
    [t('packaging:result.thickness'), `${formatNumber(design.thickness)} mm`],
    [t('packaging:result.flat'), formatBlank(design.blankLength, design.blankWidth)],
    [t('packaging:result.perBox'), formatArea(design.blankAreaM2)],
    [t('packaging:result.insideVolume'), formatLitres(design.internalVolume)],
    [t('packaging:result.outsideVolume'), formatLitres(design.externalVolume)],
    [t('packaging:result.unused'), formatPct(design.emptySpacePct)],
    [t('packaging:result.placement'), t('packaging:result.placementValue')],
  ]
  const saving = (key: 'per_box_inr' | 'total_inr', value: AutoResult['savings']) => lt(formatSaving(value, key))

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl">
          <p className="text-sm font-medium text-secondary">{design.productName}</p>
          <h2 className="mt-1 font-display text-2xl font-semibold sm:text-3xl">{t('packaging:result.ready')}</h2>
          <p className="mt-2 text-sm leading-6 text-secondary">
            {recommendation?.decision === 'research_unavailable' ? <Localized text={recommendation.message} /> : keep ? <><strong className="font-semibold text-forest">{t('packaging:result.keep')}</strong> <Localized text={recommendation?.message} /></> : existing ? <><strong className="font-semibold text-forest">{lt(advice.headline)}.</strong> <Localized text={advice.why} /></> : t('packaging:result.sized')}
          </p>
        </div>
        <Button variant="secondary" onClick={onEdit}><ArrowLeft className="size-4 shrink-0" aria-hidden="true" /> {t('packaging:result.edit')}</Button>
      </header>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <section className="work-panel lg:col-start-2 lg:row-start-1">
          <h3 className="text-sm font-medium text-secondary">{t('packaging:result.recommendedSize')}</h3>
          <p className="mt-1 break-words font-display text-2xl font-semibold tabular-nums">{formatDims(recommendedSize)}</p>
          <p className="mt-1 text-sm text-secondary">{t('packaging:result.outsideNote')}</p>
          <dl className="mt-4 divide-y divide-line">
            {[
              [t('packaging:result.insideSpace'), formatDims(design.internal)],
              [t('packaging:result.recommendedMaterial'), shownMaterial],
              [t('packaging:result.extraSpace'), `${formatNumber(design.clearance)} mm`],
              [t('packaging:result.unitCost'), formatMoney(recommendedUnit)],
              [t('packaging:result.quantity'), formatNumber(design.quantity)],
              [t('packaging:result.total'), formatMoney(recommendedOrder)],
            ].map(([label, value]) => <ResultRow key={label} label={label} value={value} />)}
          </dl>
        </section>
        <section className="min-w-0 overflow-hidden rounded-xl border border-line lg:col-start-1 lg:row-start-1" aria-label={t('packaging:result.preview')}>
          <DesignCanvas committed />
        </section>
      </div>
      {existing ? (
        <section className="work-panel">
          <div className="section-intro"><h2>{t('packaging:result.compareTitle')}</h2></div>
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <ResultRow label={t(advice.existingOuter ? 'packaging:result.currentOutside' : 'packaging:result.currentMeasured')} value={formatDims(advice.existingOuter ?? existing.size)} />
            <ResultRow label={t('packaging:result.recommendedOutside')} value={formatDims(recommendedSize)} />
            <ResultRow label={t('packaging:result.volumeDifference')} value={keep ? t('packaging:result.noChangeKept') : advice.volumeChangePercent === null ? t('packaging:result.sizeUnknown') : lt(advice.volumeValue)} />
            <ResultRow label={t('packaging:result.costDifference')} value={unitChange === null ? t('packaging:result.notAvailable') : unitChange === 0 ? t('packaging:result.noChange') : t(unitChange < 0 ? 'packaging:result.costLess' : 'packaging:result.costMore', { amount: formatMoney(Math.abs(unitChange)) })} />
          </dl>
          {altOuter ? (
            <p className="mt-3 text-sm leading-6 text-secondary">
              {t('packaging:result.ifSwitched', {
                name: materialLabel(boardAlt?.material_name, t),
                size: formatDims({ l: altOuter.length, w: altOuter.width, h: altOuter.height }),
                price: boardAlt?.unit_cost_inr != null ? formatMoney(boardAlt.unit_cost_inr) : t('packaging:result.notAvailable'),
              })}
            </p>
          ) : null}
          <p className="mt-4 text-sm leading-6 text-secondary"><Localized text={keep ? recommendation?.explanation : advice.recommendation} /></p>
        </section>
      ) : null}
      {recommendation ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <section className="work-panel">
            <div className="section-intro"><h2>{t('packaging:result.costTitle')}</h2><p><Localized text={recommendation.message} /></p></div>
            <dl className="grid gap-3 sm:grid-cols-2">
              <ResultRow label={t('packaging:result.currentCarton')} value={recommendation.current_unit_cost_inr == null ? t('packaging:result.notEntered') : formatMoney(recommendation.current_unit_cost_inr)} />
              <ResultRow label={t('packaging:result.recommendedCarton')} value={recommendedUnit == null ? t('packaging:result.notAvailable') : formatMoney(recommendedUnit)} />
            </dl>
            {recommendation.savings ? <p className="mt-3 text-sm font-semibold">{t('packaging:result.forOrder', { perBox: saving('per_box_inr', recommendation.savings), total: saving('total_inr', recommendation.savings) })}</p> : null}
            {recommendation.extra_cost && recommendation.alternative ? (
              <p className="mt-3 text-sm leading-6 text-secondary">
                {t('packaging:result.alternative', {
                  name: materialLabel(recommendation.alternative.material_name, t),
                  price: formatMoney(recommendation.alternative.unit_cost_inr ?? 0),
                  perBox: saving('per_box_inr', recommendation.extra_cost),
                  total: saving('total_inr', recommendation.extra_cost),
                })}
              </p>
            ) : null}
          </section>
          <section className="work-panel">
            <div className="section-intro">
              <h2>{t('packaging:result.materialTitle')}</h2>
              <p>{keep && boardAlt ? t('packaging:result.keepForCost', { name: shownMaterial }) : (recommendedMaterial ? shownMaterial : t('packaging:result.materialNone'))}</p>
            </div>
            <p className="text-sm leading-6 text-secondary">
              {existing ? `${t('packaging:result.materialCurrent', { name: materialLabel(existing.materialLabel, t) })} ` : ''}
              <Localized text={recommendation.material_reason ?? recommendation.explanation} />
            </p>
            {keep && boardAlt ? (
              <dl className="mt-3 grid gap-3 sm:grid-cols-2">
                <ResultRow label={t('packaging:result.paperAlt')} value={materialLabel(boardAlt.material_name, t)} />
                <ResultRow label={t('packaging:result.paperAltCost')} value={boardAlt.unit_cost_inr == null ? t('packaging:result.notAvailable') : formatMoney(boardAlt.unit_cost_inr)} />
              </dl>
            ) : null}
            <div className="mt-4 flex flex-wrap gap-2">
              <ButtonLink to="/cost" variant="secondary">{t('packaging:result.openCost')}</ButtonLink>
              <ButtonLink to="/optimise" variant="secondary">{t('packaging:result.openMaterial')}</ButtonLink>
            </div>
          </section>
        </div>
      ) : null}
      <div className={`flex items-start gap-2 rounded-lg border p-3 text-sm leading-6 ${warning || design.fragility === 'high' ? 'border-amber/40 bg-amber/10' : 'border-line bg-white'}`}>
        <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>{t('packaging:result.disclaimer')} {t(design.fragility === 'high' ? 'packaging:result.fragileTest' : 'packaging:result.untested')}</p>
      </div>
      <details className="work-panel">
        <summary className="cursor-pointer font-semibold">{t('packaging:result.technical')}</summary>
        <div className="mt-4 space-y-5">
          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {details.map(([label, value]) => <ResultRow key={label} label={label} value={value} />)}
          </dl>
          {existing ? <BeforeAfter design={design} /> : null}
          <WhyDesign design={design} />
        </div>
      </details>
      <div className="flex flex-wrap gap-3">
        <ButtonLink to="/vendors" state={{ material: recommendedMaterial ?? design.material.name }}><MapPin className="size-4 shrink-0" aria-hidden="true" />{t('actions.findVendors')}</ButtonLink>
        <ButtonLink to="/cost" variant="secondary">{t('packaging:result.reduceCost')}</ButtonLink>
        <ButtonLink to="/optimise" variant="secondary">{t('packaging:result.findMaterial')}</ButtonLink>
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
