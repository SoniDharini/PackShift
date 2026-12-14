import { useTranslation } from 'react-i18next'
import { localize } from '../i18n/index.ts'

/**
 * Text that arrived in English from the calculators, the API or a researched source.
 * When no translation exists it is shown as written and marked, never re-worded.
 */
export function Localized({ text }: { text: string | null | undefined }) {
  const { t } = useTranslation()
  const result = localize(text)
  if (result.translated || !/[A-Za-z]{3}/.test(result.text)) return <>{result.text}</>
  return (
    <>
      <span lang="en">{result.text}</span>{' '}
      <span className="whitespace-nowrap text-xs font-normal text-secondary">({t('untranslated')})</span>
    </>
  )
}
