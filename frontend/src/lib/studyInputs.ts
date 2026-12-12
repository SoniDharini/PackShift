import { requiredInternal } from './calculations.ts'
import { parseForm } from './validation.ts'
import type { Mode, ProductForm } from '../types/packaging.ts'

export const EMPTY_FORM: ProductForm = {
  name: '', category: 'General', length: '', width: '', height: '', weight: '',
  fragility: 'low', clearance: '', quantity: '',
  existingLength: '', existingWidth: '', existingHeight: '', existingBasis: 'unspecified',
  existingThickness: '', existingMaterial: '', existingUnitCost: '',
}

export function materialName(value: string) {
  return value.trim().replace(/\s+/g, ' ')
}

export function materialNameError(value: string) {
  const name = materialName(value)
  if (!/[\p{L}]/u.test(name)) return 'Enter a material name, such as PET plastic.'
  if (name.length > 80) return 'Use 80 characters or fewer for the material name.'
}

export function estimateCustomSize(form: ProductForm, mode: Mode, material: string) {
  const parsed = parseForm(form, mode)
  if (!parsed.ok || materialNameError(material)) return null
  const { name, length, width, height, clearance, quantity } = parsed.value
  return {
    name,
    material: materialName(material),
    internal: requiredInternal({ l: length, w: width, h: height }, clearance),
    clearance,
    quantity,
  }
}
