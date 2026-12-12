import { useTranslation } from 'react-i18next'
import { lt } from '../../i18n/index.ts'
import { formatDims, formatLitres, formatReduction } from '../../lib/format.ts'
import type { PackagingDesign } from '../../types/packaging.ts'
import { boundsOf, existingPalette, isoBox, proposedPalette } from '../visual/IsoBox.tsx'

export function BeforeAfter({ design }: { design: PackagingDesign }) {
  const { t } = useTranslation()
  const existing = design.existing
  if (!existing) {
    return (
      <div className="rounded-2xl border border-line bg-white p-5 shadow-card">
        <h2 className="font-display text-xl font-semibold">{t('packaging:compare.proposedCarton')}</h2>
        <p className="mt-2 text-sm leading-6 text-secondary">
          {t('packaging:compare.noExisting', { size: formatDims(design.external) })}
        </p>
      </div>
    )
  }

  const gap = Math.max(existing.size.l, design.external.l) * 0.4 + 140
  const before = isoBox(existing.size.l, existing.size.w, existing.size.h, 0, existingPalette)
  const after = isoBox(
    design.external.l,
    design.external.w,
    design.external.h,
    existing.size.l + existing.size.w + gap,
    proposedPalette,
  )
  const points: [number, number][] = [
    ...before.points,
    ...after.points,
    [before.label[0], before.label[1] + 78],
    [after.label[0], after.label[1] + 78],
  ]
  const bounds = boundsOf(points, 18)
  const font = Math.max(14, bounds.width * 0.028)
  const stroke = Math.max(1.4, font * 0.08)

  return (
    <section className="rounded-2xl border border-line bg-white p-5 shadow-card">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 className="font-display text-xl font-semibold">{t('packaging:compare.title')}</h2>
          <p className="mt-1 text-sm text-secondary">{t('packaging:compare.note')}</p>
        </div>
        <p className="text-sm font-semibold text-emerald-deep">
          {design.existing?.basis === 'external'
            ? design.volumeReductionPct !== null && Math.abs(design.volumeReductionPct) <= 0.05
              ? t('packaging:compare.sameVolume')
              : lt(formatReduction(design.volumeReductionPct))
            : t('packaging:compare.notConfirmed')}
        </p>
      </div>
      <svg viewBox={bounds.viewBox} role="img" aria-label={t('packaging:compare.aria')} className="mt-4 h-auto w-full">
        {[before, after].map((model) =>
          model.faces.map((face) => (
            <path key={`${model.label[0]}-${face.id}`} d={face.d} fill={face.fill} stroke={model.stroke} strokeWidth={stroke} strokeLinejoin="round" />
          )),
        )}
        <text x={before.label[0]} y={before.label[1] + font * 1.4} textAnchor="middle" fontSize={font} fill="#142923" fontFamily="Inter, 'Noto Sans Devanagari', sans-serif">
          {t('packaging:compare.stated')}
        </text>
        <text x={before.label[0]} y={before.label[1] + font * 2.6} textAnchor="middle" fontSize={font * 0.82} fill="#4A5C54" fontFamily="Inter, 'Noto Sans Devanagari', sans-serif">
          {formatDims(existing.size)} · {formatLitres(existing.volume)}
        </text>
        <text x={after.label[0]} y={after.label[1] + font * 1.4} textAnchor="middle" fontSize={font} fill="#142923" fontFamily="Inter, 'Noto Sans Devanagari', sans-serif">
          {t('packaging:compare.proposed')}
        </text>
        <text x={after.label[0]} y={after.label[1] + font * 2.6} textAnchor="middle" fontSize={font * 0.82} fill="#4A5C54" fontFamily="Inter, 'Noto Sans Devanagari', sans-serif">
          {formatDims(design.external)} · {formatLitres(design.externalVolume)}
        </text>
      </svg>
    </section>
  )
}
