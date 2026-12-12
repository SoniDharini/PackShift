import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { calculateDesign } from '../lib/calculations.ts'
import { EXAMPLE_FORM, EXAMPLE_MODE } from '../lib/example.ts'
import { cloneMaterials } from '../lib/materials.ts'
import { EMPTY_FORM } from '../lib/studyInputs.ts'
import { generatedCartonForm, parseForm, type FieldErrors } from '../lib/validation.ts'
import { generateDesign } from '../services/designService.ts'
import type { MaterialId, MaterialOption, Mode, PackagingDesign, ProductForm } from '../types/packaging.ts'

type Status = 'ready' | 'loading' | 'error'
type SharedKey = 'quantity' | 'existingUnitCost' | 'existingMaterial'

interface DesignContextValue {
  mode: Mode
  form: ProductForm
  materials: MaterialOption[]
  selectedMaterialId: MaterialId
  draftMaterialId: MaterialId
  status: Status
  showErrors: boolean
  errors: FieldErrors
  formError: string | null
  generatedAt: string
  isDirty: boolean
  liveDesign: PackagingDesign | null
  committedDesign: PackagingDesign | null
  comparisons: PackagingDesign[]
  setMode: (mode: Mode) => void
  setField: (key: keyof ProductForm, value: string) => void
  selectMaterial: (id: MaterialId) => void
  selectDraftMaterial: (id: MaterialId) => void
  updateMaterial: (id: MaterialId, patch: Partial<Pick<MaterialOption, 'thickness' | 'pricePerM2' | 'conversion' | 'insertCost'>>) => void
  updateCommittedFields: (partial: Partial<Pick<ProductForm, SharedKey>>) => void
  resetMaterials: () => void
  resetExample: (mode?: Mode) => void
  applyGeneratedCarton: () => void
  generate: (materialId?: MaterialId) => Promise<boolean>
}

const DesignContext = createContext<DesignContextValue | null>(null)

function formKey(form: ProductForm, mode: Mode) {
  return JSON.stringify({ form, mode })
}

function clamp(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min
  return Math.min(max, Math.max(min, value))
}

export function DesignProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(EXAMPLE_MODE)
  const [form, setForm] = useState<ProductForm>({ ...EMPTY_FORM })
  const [materials, setMaterials] = useState<MaterialOption[]>(cloneMaterials)
  const [selectedMaterialId, setSelectedMaterialId] = useState<MaterialId>('standard')
  const [draftMaterialId, selectDraftMaterial] = useState<MaterialId>('standard')
  const [committedForm, setCommittedForm] = useState<ProductForm>({ ...EMPTY_FORM })
  const [committedMode, setCommittedMode] = useState<Mode>(EXAMPLE_MODE)
  const [status, setStatus] = useState<Status>('ready')
  const [showErrors, setShowErrors] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [generatedAt, setGeneratedAt] = useState(() => new Date().toISOString())
  const requestId = useRef(0)
  const materialsRef = useRef(materials)
  materialsRef.current = materials
  const committedRef = useRef(committedForm)
  const committedModeRef = useRef(committedMode)
  committedRef.current = committedForm
  committedModeRef.current = committedMode

  const selectedMaterial = materials.find((material) => material.id === selectedMaterialId) ?? materials[0]
  const draftMaterial = materials.find((material) => material.id === draftMaterialId) ?? materials[0]

  const liveDesign = useMemo(() => {
    const parsed = parseForm(form, mode)
    if (!parsed.ok) return null
    return calculateDesign(parsed.value, draftMaterial)
  }, [form, mode, draftMaterial])

  const committedDesign = useMemo(() => {
    const parsed = parseForm(committedForm, committedMode)
    if (!parsed.ok) return null
    return calculateDesign(parsed.value, selectedMaterial)
  }, [committedForm, committedMode, selectedMaterial])

  const comparisons = useMemo(() => {
    const parsed = parseForm(committedForm, committedMode)
    if (!parsed.ok) return []
    return materials.map((material) => calculateDesign(parsed.value, material))
  }, [committedForm, committedMode, materials])

  const errors = useMemo(() => {
    if (!showErrors) return {}
    const parsed = parseForm(form, mode)
    return parsed.ok ? {} : parsed.errors
  }, [form, mode, showErrors])

  const setField = useCallback((key: keyof ProductForm, value: string) => {
    setForm((current) => ({ ...current, [key]: value }) as ProductForm)
  }, [])

  const updateMaterial = useCallback(
    (id: MaterialId, patch: Partial<Pick<MaterialOption, 'thickness' | 'pricePerM2' | 'conversion' | 'insertCost'>>) => {
      materialsRef.current = materialsRef.current.map((material) => {
        if (material.id !== id) return material
        return {
          ...material,
          thickness: patch.thickness === undefined ? material.thickness : clamp(patch.thickness, 1, 15),
          pricePerM2: patch.pricePerM2 === undefined ? material.pricePerM2 : clamp(patch.pricePerM2, 0, 10000),
          conversion: patch.conversion === undefined ? material.conversion : clamp(patch.conversion, 0, 10000),
          insertCost: patch.insertCost === undefined ? material.insertCost : clamp(patch.insertCost, 0, 10000),
        }
      })
      setMaterials(materialsRef.current)
    },
    [],
  )
  const updateCommittedFields = useCallback((partial: Partial<Pick<ProductForm, SharedKey>>) => {
    const current = committedRef.current
    const next = { ...current, ...partial }
    if (!parseForm(next, committedModeRef.current).ok) return
    setCommittedForm(next)
    setForm((draft) => {
      const merged = { ...draft }
      let changed = false
      if (partial.quantity !== undefined && draft.quantity === current.quantity && draft.quantity !== partial.quantity) {
        merged.quantity = partial.quantity
        changed = true
      }
      if (
        partial.existingUnitCost !== undefined &&
        draft.existingUnitCost === current.existingUnitCost &&
        draft.existingUnitCost !== partial.existingUnitCost
      ) {
        merged.existingUnitCost = partial.existingUnitCost
        changed = true
      }
      if (
        partial.existingMaterial !== undefined &&
        draft.existingMaterial === current.existingMaterial &&
        draft.existingMaterial !== partial.existingMaterial
      ) {
        merged.existingMaterial = partial.existingMaterial
        changed = true
      }
      return changed ? merged : draft
    })
  }, [])

  const resetMaterials = useCallback(() => {
    const next = cloneMaterials()
    materialsRef.current = next
    setMaterials(next)
    setSelectedMaterialId('standard')
    selectDraftMaterial('standard')
  }, [])

  const selectMaterial = useCallback((id: MaterialId) => {
    setSelectedMaterialId(id)
    selectDraftMaterial(id)
  }, [])

  const resetExample = useCallback((exampleMode = EXAMPLE_MODE) => {
    requestId.current += 1
    setMode(exampleMode)
    setForm({ ...EXAMPLE_FORM })
    selectDraftMaterial('standard')
    setShowErrors(false)
    setFormError(null)
    setStatus('ready')
  }, [])

  const generate = useCallback(async (materialId?: MaterialId) => {
    const parsed = parseForm(form, mode)
    setShowErrors(true)
    if (!parsed.ok) {
      setStatus('error')
      setFormError(null)
      return false
    }
    const id = requestId.current + 1
    requestId.current = id
    setStatus('loading')
    setFormError(null)
    try {
      const board = materialsRef.current.find((item) => item.id === materialId) ?? draftMaterial
      await generateDesign(parsed.value, board)
      if (id !== requestId.current) return false
      selectMaterial(board.id)
      setCommittedForm({ ...form })
      setCommittedMode(mode)
      setGeneratedAt(new Date().toISOString())
      setStatus('ready')
      return true
    } catch {
      if (id !== requestId.current) return false
      setStatus('error')
      setFormError('The design could not be calculated. Check the measurements and try again.')
      return false
    }
  }, [draftMaterial, form, mode, selectMaterial])

  const committedDesignRef = useRef(committedDesign)
  committedDesignRef.current = committedDesign

  const applyGeneratedCarton = useCallback(() => {
    const design = committedDesignRef.current
    if (!design) return
    setMode('redesign')
    selectDraftMaterial(design.material.id)
    setForm((current) => generatedCartonForm(committedRef.current, design, current.existingUnitCost))
  }, [])

  const value = useMemo<DesignContextValue>(
    () => ({
      mode,
      form,
      materials,
      selectedMaterialId,
      draftMaterialId,
      status,
      showErrors,
      errors,
      formError,
      generatedAt,
      isDirty: draftMaterialId !== selectedMaterialId || formKey(form, mode) !== formKey(committedForm, committedMode),
      liveDesign,
      committedDesign,
      comparisons,
      setMode,
      setField,
      selectMaterial,
      selectDraftMaterial,
      updateMaterial,
      updateCommittedFields,
      resetMaterials,
      resetExample,
      applyGeneratedCarton,
      generate,
    }),
    [
      mode,
      form,
      materials,
      selectedMaterialId,
      draftMaterialId,
      status,
      showErrors,
      errors,
      formError,
      generatedAt,
      committedForm,
      committedMode,
      liveDesign,
      committedDesign,
      comparisons,
      setField,
      selectMaterial,
      updateMaterial,
      updateCommittedFields,
      resetMaterials,
      resetExample,
      applyGeneratedCarton,
      generate,
    ],
  )

  return <DesignContext.Provider value={value}>{children}</DesignContext.Provider>
}

export function useDesign() {
  const value = useContext(DesignContext)
  if (!value) throw new Error('useDesign must be used within DesignProvider')
  return value
}
