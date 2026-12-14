import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import enCommon from '../locales/en/common.json'
import enDashboard from '../locales/en/dashboard.json'
import enOptimization from '../locales/en/optimization.json'
import enPackaging from '../locales/en/packaging.json'
import enValidation from '../locales/en/validation.json'
import enVendors from '../locales/en/vendors.json'
import hiCommon from '../locales/hi/common.json'
import hiDashboard from '../locales/hi/dashboard.json'
import hiGenerated from '../locales/hi/generated.json'
import hiOptimization from '../locales/hi/optimization.json'
import hiPackaging from '../locales/hi/packaging.json'
import hiValidation from '../locales/hi/validation.json'
import hiVendors from '../locales/hi/vendors.json'
import { compileTemplates, translateText, type Compiled } from './localize.ts'

export const LANGUAGES = ['en', 'hi'] as const
export type Language = (typeof LANGUAGES)[number]
const STORAGE_KEY = 'packshift.language'

function storedLanguage(): Language {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === 'hi' ? 'hi' : 'en'
  } catch {
    return 'en'
  }
}

void i18n.use(initReactI18next).init({
  resources: {
    en: { common: enCommon, dashboard: enDashboard, packaging: enPackaging, optimization: enOptimization, vendors: enVendors, validation: enValidation },
    hi: { common: hiCommon, dashboard: hiDashboard, packaging: hiPackaging, optimization: hiOptimization, vendors: hiVendors, validation: hiValidation },
  },
  lng: storedLanguage(),
  fallbackLng: 'en',
  defaultNS: 'common',
  interpolation: { escapeValue: false },
  returnNull: false,
})

function applyLanguage(language: string) {
  document.documentElement.lang = language === 'hi' ? 'hi' : 'en'
}

applyLanguage(i18n.language)
i18n.on('languageChanged', applyLanguage)

export function currentLanguage(): Language {
  return i18n.language === 'hi' ? 'hi' : 'en'
}

export function setLanguage(language: Language) {
  try {
    window.localStorage.setItem(STORAGE_KEY, language)
  } catch {
    // Private browsing can refuse storage. The choice still applies to this visit.
  }
  void i18n.changeLanguage(language)
}

let hindi: Compiled | null = null
const memo = new Map<string, { text: string; translated: boolean }>()

/** Text written in English by the calculators or the API, shown in the selected language where a template exists. */
export function localize(text: string | null | undefined): { text: string; translated: boolean } {
  const value = text ?? ''
  if (currentLanguage() !== 'hi' || !value) return { text: value, translated: true }
  const known = memo.get(value)
  if (known) return known
  hindi ??= compileTemplates(hiGenerated as Record<string, string>)
  const result = translateText(hindi, value)
  if (memo.size > 2000) memo.clear()
  memo.set(value, result)
  return result
}

export function lt(text: string | null | undefined): string {
  return localize(text).text
}

export default i18n
