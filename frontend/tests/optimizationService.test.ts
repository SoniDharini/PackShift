import assert from 'node:assert/strict'
import { test } from 'node:test'
import { calculateDesign } from '../src/lib/calculations.ts'
import { EXAMPLE_FORM } from '../src/lib/example.ts'
import { formatSaving } from '../src/lib/format.ts'
import { cloneMaterials } from '../src/lib/materials.ts'
import { parseForm } from '../src/lib/validation.ts'
import { fetchCostOptimization, fetchRecommendations, optimizationRequest } from '../src/services/optimizationService.ts'

function design(mode: 'create' | 'redesign') {
  const parsed = parseForm({ ...EXAMPLE_FORM, existingBasis: 'internal' }, mode)
  assert.ok(parsed.ok)
  return calculateDesign(parsed.value, cloneMaterials()[0])
}

test('the optimisation request sends the generated carton and leaves unknown values empty', () => {
  const created = design('create')
  const body = optimizationRequest(created, { preference: 'most_sustainable' })
  assert.equal(body.current_packaging.material_name, null)
  assert.equal(body.current_packaging.cost_per_box_inr, null)
  assert.equal(body.requirements, null)
  assert.deepEqual(body.candidate_materials, [])
  assert.equal(body.preference, 'most_sustainable')
  assert.equal(body.reported_result.sheet_area_m2, created.blankAreaM2)
  assert.deepEqual(body.reported_result.internal_mm, { length: created.internal.l, width: created.internal.w, height: created.internal.h })
  assert.equal(body.selected_material.board_thickness_mm, created.thickness)
})

test('a redesign sends the current material and cost, and the user can override both', () => {
  const redesign = design('redesign')
  const body = optimizationRequest(redesign)
  assert.equal(body.current_packaging.material_name, redesign.existing?.materialLabel)
  assert.equal(body.current_packaging.cost_per_box_inr, redesign.existing?.unitCost)
  const custom = optimizationRequest(redesign, { currentMaterial: '  Bagasse ', currentCost: null, quantity: 20000, minEct: 6 })
  assert.equal(custom.current_packaging.material_name, 'Bagasse')
  assert.equal(custom.current_packaging.cost_per_box_inr, null)
  assert.equal(custom.quantity, 20000)
  assert.deepEqual(custom.requirements, { min_ect_value: 6, ect_unit: 'kN/m' })
})

test('optimisation calls surface validation and service errors', async (context) => {
  const fetch = context.mock.method(globalThis, 'fetch', async () => Response.json({ status: 'error', errors: [{ field: 'quantity', message: 'Input should be greater than or equal to 1' }] }, { status: 422 }))
  await assert.rejects(() => fetchCostOptimization(design('create'), {}), /Please check your details: Input should be greater/)
  fetch.mock.mockImplementation(async () => Response.json({ status: 'error', errors: [{ field: 'service', message: 'The optimisation service could not complete this request.' }] }, { status: 503 }))
  await assert.rejects(() => fetchRecommendations(design('create'), {}), /could not complete this request/)
  fetch.mock.mockImplementation(async () => Response.json({ status: 'success' }))
  await assert.rejects(() => fetchRecommendations(design('create'), {}), /complete result/)
  fetch.mock.mockImplementation(async () => { throw new TypeError('network down') })
  await assert.rejects(() => fetchCostOptimization(design('create'), {}), /couldn’t reach/)
})

test('savings text never shows a saving for a cost increase', () => {
  assert.equal(formatSaving(null, 'per_box_inr'), 'Needs your current cost')
  assert.match(formatSaving({ per_box_inr: 10.5, total_inr: 105000, percent: 42, direction: 'decrease' }, 'per_box_inr'), /10\.50 saved \(42\.0%\)/)
  assert.match(formatSaving({ per_box_inr: -2.5, total_inr: -25000, percent: -20.83, direction: 'increase' }, 'total_inr'), /25,000(\.00)? more$/)
})
