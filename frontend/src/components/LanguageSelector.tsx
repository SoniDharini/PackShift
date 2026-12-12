import { useTranslation } from 'react-i18next'
import { cn } from '../lib/cn.ts'
import { currentLanguage, setLanguage, type Language } from '../i18n/index.ts'

const OPTIONS: { value: Language; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'हिन्दी' },
]

/** Changes the display language only. No request is sent and no page state is reset. */
export function LanguageSelector() {
  const { t } = useTranslation()
  const active = currentLanguage()
  return (
    <div role="group" aria-label={t('language.label')} className="flex shrink-0 items-center rounded-lg border border-line bg-white p-0.5 text-sm">
      {OPTIONS.map((option, index) => (
        <span key={option.value} className="flex items-center">
          {index ? <span aria-hidden="true" className="px-0.5 text-line">|</span> : null}
          <button
            type="button"
            lang={option.value}
            aria-pressed={active === option.value}
            onClick={() => { if (active !== option.value) setLanguage(option.value) }}
            className={cn('min-h-9 rounded-md px-2.5 font-medium', active === option.value ? 'bg-[#DCFCE7] text-emerald-deep' : 'text-secondary hover:text-forest')}
          >
            {option.label}
          </button>
        </span>
      ))}
    </div>
  )
}
