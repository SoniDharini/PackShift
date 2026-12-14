import { useTranslation } from 'react-i18next'
import { lt } from '../../i18n/index.ts'
import type { PackagingDesign } from '../../types/packaging.ts'

export function WhyDesign({ design }: { design: PackagingDesign }) {
  const { t } = useTranslation()
  return (
    <div>
      <p className="text-sm leading-6 text-secondary">{t('packaging:why.intro')}</p>
      <div className="mt-5 grid gap-6 lg:grid-cols-2">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-secondary">{t('packaging:why.formulas')}</h3>
          <dl className="mt-3 space-y-3">
            {design.formulae.map((line) => (
              <div key={line.label}>
                <dt className="text-xs font-medium text-forest">{lt(line.label)}</dt>
                <dd className="mt-0.5 break-words text-sm leading-5 text-secondary tabular-nums">{lt(line.expression)}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-secondary">{t('packaging:why.assumptions')}</h3>
          <ul className="mt-3 space-y-2 text-sm leading-6 text-secondary">
            {design.assumptions.map((item) => (
              <li key={item}>{lt(item)}</li>
            ))}
          </ul>
          <h3 className="mt-5 text-xs font-semibold uppercase tracking-[0.14em] text-secondary">{t('packaging:why.notes')}</h3>
          <ul className="mt-3 space-y-2 text-sm leading-6 text-forest">
            {design.notes.map((item) => (
              <li key={item}>{lt(item)}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}
