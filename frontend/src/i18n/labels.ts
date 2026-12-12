import type { TFunction } from 'i18next'
import { DEFAULT_MATERIALS } from '../lib/materials.ts'
import { lt } from './index.ts'

/**
 * Display name for a material. The three built-in boards have translated names.
 * A name typed by the user or found by research is shown exactly as it is.
 */
export function materialLabel(name: string | null | undefined, t: TFunction): string {
  const value = (name ?? '').trim()
  const preset = DEFAULT_MATERIALS.find((item) => item.name.toLowerCase() === value.toLowerCase())
  return preset ? t(`optimization:board.items.${preset.id}.name`) : lt(value)
}
