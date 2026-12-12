import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { materialName } from '../../lib/studyInputs.ts'
import type { MaterialOption } from '../../types/packaging.ts'
import { Field } from './Field.tsx'

export function MaterialSelect({ id, label, value, materials, onChange, error, current = false }: {
  id: string
  label: string
  value: string
  materials: readonly MaterialOption[]
  onChange: (value: string, custom: boolean) => void
  error?: string
  current?: boolean
}) {
  const { t } = useTranslation()
  const [customEntry, setCustomEntry] = useState<string | null>(null)
  const normalized = materialName(value).toLowerCase()
  const known = materials.find((item) => item.name.toLowerCase() === normalized)
  const legacy = current && normalized === 'single-wall corrugated' ? materials.find((item) => item.id === 'standard') : undefined
  const selected = customEntry === value ? 'other' : (known ?? legacy)?.id ?? (value ? 'other' : '')

  return (
    <div className="space-y-3">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
        <select
          id={id}
          className="form-control mt-1.5"
          value={selected}
          aria-invalid={error && selected !== 'other' ? true : undefined}
          aria-describedby={error && selected !== 'other' ? `${id}-error` : undefined}
          onChange={(event) => {
            const option = event.target.value
            setCustomEntry(option === 'other' ? '' : null)
            onChange(materials.find((item) => item.id === option)?.name ?? '', option === 'other')
          }}
        >
          <option value="" disabled>{t('materials.choose')}</option>
          {materials.map((item) => <option key={item.id} value={item.id}>{t(`materials.${item.id}`)}</option>)}
          <option value="other">{t('materials.other')}</option>
        </select>
      </label>
      {selected === 'other' ? (
        <Field label={t('materials.customLabel')} name={`${id}-custom`} value={value} inputMode="text" required placeholder={t('materials.customPlaceholder')}
          onChange={(text) => { setCustomEntry(text); onChange(text, true) }} error={error} />
      ) : error ? <p id={`${id}-error`} className="text-sm text-danger">{error}</p> : null}
    </div>
  )
}
