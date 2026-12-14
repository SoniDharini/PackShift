import { useTranslation } from 'react-i18next'
import { lt } from '../../i18n/index.ts'
import { describeEvaluation } from '../../lib/evaluationCopy.ts'
import { formatArea, formatDims, formatLitres, formatMoney, formatPct } from '../../lib/format.ts'
import { cn } from '../../lib/cn.ts'
import type { PackagingDesign } from '../../types/packaging.ts'

export function ComparisonTable({ designs, selectedId }: { designs: PackagingDesign[]; selectedId: string }) {
  const { t } = useTranslation()
  const existing = designs[0]?.existing ?? null
  const selected = designs.find((design) => design.material.id === selectedId) ?? designs[0]
  const view = selected ? describeEvaluation(selected, null, false, designs) : null
  const options = new Map((view?.costOptions ?? []).map((item) => [item.id, item]))
  const difference = (value: number | null | undefined) =>
    value == null ? '—' : value === 0 ? t('words.same') : t(value > 0 ? 'optimization:table.amountMore' : 'optimization:table.amountLess', { amount: formatMoney(Math.abs(value)) })
  const rows = [
    {
      label: t('optimization:table.outerSize'),
      existing: existing ? formatDims(existing.size) : '—',
      cell: (design: PackagingDesign) => formatDims(design.external),
    },
    {
      label: t('optimization:table.volume'),
      existing: existing
        ? t(existing.basis === 'external' ? 'optimization:table.valueOuter' : existing.basis === 'internal' ? 'optimization:table.valueInternal' : 'optimization:table.valueStated', { value: formatLitres(existing.volume) })
        : '—',
      cell: (design: PackagingDesign) => formatLitres(design.externalVolume),
    },
    {
      label: t('optimization:table.unused'),
      existing: !existing ? '—' : view?.showExistingUnused ? formatPct(existing.emptySpacePct) : t('optimization:table.notAvailable'),
      cell: (design: PackagingDesign) => formatPct(design.emptySpacePct),
    },
    {
      label: t('optimization:table.sheet'),
      existing: !existing ? '—' : view?.showExistingSheet ? formatArea(existing.estimatedBlankAreaM2) : t('optimization:table.notApplicable'),
      cell: (design: PackagingDesign) => formatArea(design.blankAreaM2),
    },
    {
      label: t('optimization:table.insert'),
      existing: t('optimization:table.notEntered'),
      cell: (design: PackagingDesign) => (design.material.insertName ? t(`optimization:board.items.${design.material.id}.insertName`, design.material.insertName) : t('words.none')),
    },
    {
      label: t('optimization:table.unitCost'),
      existing: existing ? formatMoney(existing.unitCost) : '—',
      cell: (design: PackagingDesign) => formatMoney(design.unitCost),
    },
    {
      label: t('optimization:table.orderCost'),
      existing: existing ? formatMoney(existing.orderCost) : '—',
      cell: (design: PackagingDesign) => formatMoney(design.orderCost),
    },
    {
      label: t('optimization:table.diffUnit'),
      existing: existing ? t('optimization:table.baseline') : '—',
      cell: (design: PackagingDesign) => difference(options.get(design.material.id)?.perUnitDifference),
    },
    {
      label: t('optimization:table.diffOrder'),
      existing: existing ? t('optimization:table.baseline') : '—',
      cell: (design: PackagingDesign) => difference(options.get(design.material.id)?.orderDifference),
    },
    {
      label: t('optimization:table.fits'),
      existing: '—',
      cell: (design: PackagingDesign) => t(options.get(design.material.id)?.fitsRequiredInside ? 'words.yes' : 'words.no'),
    },
    {
      label: t('optimization:table.protection'),
      existing: '—',
      cell: (design: PackagingDesign) => t(options.get(design.material.id)?.protectionTested ? 'optimization:table.tested' : 'optimization:table.notTested'),
    },
    {
      label: t('optimization:table.recommendation'),
      existing: '—',
      cell: (design: PackagingDesign) => {
        const text = options.get(design.material.id)?.recommendation
        return text ? lt(text) : '—'
      },
    },
  ]

  return (
    <section className="rounded-2xl border border-line bg-white shadow-card">
      <div className="border-b border-line px-5 py-4">
        <h2 className="font-display text-xl font-semibold">{t('optimization:table.title')}</h2>
        <p className="mt-1 text-sm text-secondary">{t('optimization:table.intro')}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="text-xs uppercase tracking-[0.12em] text-secondary">
            <tr className="border-b border-line">
              <th className="px-5 py-3 font-semibold">{t('optimization:table.measure')}</th>
              <th className="px-4 py-3 font-semibold">{t('optimization:table.existing')}</th>
              {designs.map((design) => (
                <th
                  key={design.material.id}
                  className={cn('px-4 py-3 font-semibold', design.material.id === selectedId && 'bg-emerald/10 text-forest')}
                >
                  {t(`optimization:board.items.${design.material.id}.name`, design.material.name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label} className="border-b border-line/80 last:border-0">
                <th className="px-5 py-3 font-medium text-forest">{row.label}</th>
                <td className="px-4 py-3 tabular-nums text-secondary">{row.existing}</td>
                {designs.map((design) => (
                  <td
                    key={design.material.id}
                    className={cn('px-4 py-3 tabular-nums', design.material.id === selectedId && 'bg-emerald/10 font-medium')}
                  >
                    {row.cell(design)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
