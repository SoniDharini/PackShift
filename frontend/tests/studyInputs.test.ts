import assert from 'node:assert/strict'
import { test } from 'node:test'
import { calculateDesign } from '../src/lib/calculations.ts'
import { EXAMPLE_FORM } from '../src/lib/example.ts'
import { cloneMaterials } from '../src/lib/materials.ts'
import { EMPTY_FORM, estimateCustomSize, materialNameError } from '../src/lib/studyInputs.ts'
import { parseForm } from '../src/lib/validation.ts'
import { fetchOptimisation, optimiseRequest } from '../src/services/optimiseService.ts'

function customCurrent() {
  const parsed = parseForm({
    ...EXAMPLE_FORM, existingBasis: 'internal', existingMaterial: ' PET   Plastic ', existingThickness: '4',
  }, 'redesign')
  assert.ok(parsed.ok)
  return calculateDesign(parsed.value, cloneMaterials()[0])
}

test('a blank first visit cannot report a generated design', () => {
  assert.equal(parseForm(EMPTY_FORM, 'create').ok, false)
  assert.equal(parseForm(EMPTY_FORM, 'redesign').ok, false)
})

test('a custom proposed material returns the normal inside size without assigning board properties', () => {
  assert.ok(materialNameError('   '))
  assert.ok(materialNameError('42'))
  assert.equal(materialNameError('Bamboo Fibre'), undefined)
  assert.equal(estimateCustomSize(EMPTY_FORM, 'create', 'PET Plastic'), null)
  assert.equal(estimateCustomSize(EXAMPLE_FORM, 'create', ' '), null)
  const estimate = estimateCustomSize(EXAMPLE_FORM, 'create', ' Bamboo  Fibre ')
  const parsed = parseForm(EXAMPLE_FORM, 'create')
  assert.ok(parsed.ok)
  assert.deepEqual(estimate, {
    name: EXAMPLE_FORM.name,
    material: 'Bamboo Fibre',
    internal: calculateDesign(parsed.value, cloneMaterials()[0]).internal,
    clearance: 20,
    quantity: 240,
  })
})

test('the material API receives the custom current name with no borrowed board thickness', () => {
  const request = optimiseRequest(customCurrent(), 'lowest_material')
  assert.equal(request?.current_packaging.material_name, 'PET Plastic')
  assert.equal(request?.current_packaging.board_thickness_mm, null)
  assert.equal(request?.current_packaging.dimension_type, 'internal')
  assert.equal(request?.preference, 'lowest_material')
  assert.equal(parseForm({ ...EXAMPLE_FORM, existingMaterial: 'PET Plastic' }, 'redesign').ok, false)
})

test('material requests tolerate optional data and reject server errors and incomplete results', async (context) => {
  const payload = {
    candidates: [],
    current_generated: {},
    existing_packaging: { material_name: 'PET Plastic' },
    comparison: {},
  }
  const fetch = context.mock.method(globalThis, 'fetch', async () => Response.json(payload))
  const result = await fetchOptimisation(customCurrent(), 'balanced')
  assert.deepEqual(result.warnings, [])
  assert.deepEqual(result.assumptions, [])
  assert.equal(result.evaluation, undefined)
  fetch.mock.mockImplementation(async () => new Response('temporarily unavailable', { status: 503 }))
  await assert.rejects(() => fetchOptimisation(customCurrent(), 'balanced'), /Please try again/)
  fetch.mock.mockImplementation(async () => Response.json({}))
  await assert.rejects(() => fetchOptimisation(customCurrent(), 'balanced'), /complete result/)
})
