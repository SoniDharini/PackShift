import { LoaderCircle } from 'lucide-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { lt } from '../../i18n/index.ts'
import { calculateDesign } from '../../lib/calculations.ts'
import { isCorrugatedBoard } from '../../lib/packMaterial.ts'
import { materialNameError } from '../../lib/studyInputs.ts'
import { parseForm, type FieldErrors } from '../../lib/validation.ts'
import { fetchAutoMaterial, type AutoResult } from '../../services/optimizationService.ts'
import { useDesign } from '../../state/DesignContext.tsx'
import { CATEGORIES, type MaterialId, type Mode } from '../../types/packaging.ts'
import { Button } from '../ui/Button.tsx'
import { Field, SelectField } from '../ui/Field.tsx'
import { MaterialSelect } from '../ui/MaterialSelect.tsx'
import { focusInvalidField } from './DirtyNotice.tsx'

export function InputPanel({ mode, onGenerated }: {
  mode: Mode
  onGenerated: (recommendation: AutoResult | null) => void
}) {
  const { t } = useTranslation()
  const { form, status, formError, materials, draftMaterialId, committedDesign, setField, selectDraftMaterial, updateMaterial, generate, resetExample, applyGeneratedCarton } = useDesign()
  const [submitted, setSubmitted] = useState(false)
  const [exampleVersion, setExampleVersion] = useState(0)
  const [recommending, setRecommending] = useState(false)
  const pending = useRef(false)
  const redesign = mode === 'redesign'
  const parsed = parseForm(form, mode)
  const rawErrors: FieldErrors = submitted && !parsed.ok ? parsed.errors : {}
  // The checks are unchanged. Only the wording shown to the user follows the selected language.
  const errors = Object.fromEntries(Object.entries(rawErrors).map(([key, message]) => [key, lt(message)])) as FieldErrors
  const currentNameError = redesign ? materialNameError(form.existingMaterial) : undefined
  const corrugated = isCorrugatedBoard(form.existingMaterial)
  const material = materials.find((item) => item.id === draftMaterialId)
  const hasOutside = form.existingBasis === 'external'
  const side = `packaging:input.dims.${form.existingBasis}` as const

  const thickness = (
    <Field label={t(hasOutside ? 'packaging:input.thickness' : 'packaging:input.thicknessOptional')} name="existingThickness" unit="mm" placeholder="4"
      value={form.existingThickness} onChange={(value) => setField('existingThickness', value)} error={errors.existingThickness} />
  )

  return (
    <form id="design-form" className="space-y-6" noValidate onSubmit={async (event) => {
      event.preventDefault()
      if (pending.current) return
      setSubmitted(true)
      if (!parsed.ok || currentNameError) {
        focusInvalidField()
        return
      }
      pending.current = true
      setRecommending(true)
      let recommendation: AutoResult | null = null
      try {
        recommendation = await fetchAutoMaterial(calculateDesign(parsed.value, material ?? materials[0]))
        const chosen = recommendation.recommended_material
        const keep = recommendation.decision === 'keep_existing' || recommendation.decision === 'research_unavailable'
        const preset = (chosen?.preset_id ?? draftMaterialId) as MaterialId
        if (!keep && chosen?.thickness_mm && chosen.price_per_m2_inr != null && chosen.conversion_cost_per_box_inr != null) {
          updateMaterial(preset, {
            thickness: chosen.thickness_mm,
            pricePerM2: chosen.price_per_m2_inr,
            conversion: chosen.conversion_cost_per_box_inr,
            insertCost: chosen.insert_cost_per_box_inr ?? 0,
          })
          selectDraftMaterial(preset)
        }
        const wall = Number(form.existingThickness)
        if (keep && Number.isFinite(wall) && wall > 0) updateMaterial(draftMaterialId, { thickness: wall })
        if (await generate(keep ? draftMaterialId : preset)) onGenerated(recommendation)
      } catch {
        if (await generate()) onGenerated(null)
      } finally {
        pending.current = false
        setRecommending(false)
      }
    }}>
      <fieldset disabled={status === 'loading'} className="min-w-0 space-y-6">
        <section className="work-panel" aria-labelledby="product-heading">
          <div className="section-intro">
            <h2 id="product-heading">{t('packaging:input.productTitle')}</h2>
            <p>{t('packaging:input.productIntro')}</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t('packaging:input.name')} name="name" inputMode="text" placeholder={t('packaging:input.namePlaceholder')} value={form.name} onChange={(v) => setField('name', v)} error={errors.name} />
            <SelectField label={t('packaging:input.category')} name="category" value={form.category} onChange={(v) => setField('category', v)} options={CATEGORIES} optionLabel={(option) => t(`categories.${option}`, option)} />
          </div>
          <div className="mt-4 grid items-end gap-4 sm:grid-cols-3">
            <Field label={t('packaging:input.length')} name="length" unit="mm" placeholder="120" value={form.length} onChange={(v) => setField('length', v)} error={errors.length} />
            <Field label={t('packaging:input.width')} name="width" unit="mm" placeholder="90" value={form.width} onChange={(v) => setField('width', v)} error={errors.width} />
            <Field label={t('packaging:input.height')} name="height" unit="mm" placeholder="100" value={form.height} onChange={(v) => setField('height', v)} error={errors.height} />
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label={t('packaging:input.weight')} name="weight" unit="g" placeholder="350" value={form.weight} onChange={(v) => setField('weight', v)} error={errors.weight} />
          </div>
        </section>

        {redesign ? (
          <section className="work-panel" aria-labelledby="current-heading">
            <div className="section-intro">
              <h2 id="current-heading">{t('packaging:input.currentTitle')}</h2>
              <p>{t('packaging:input.currentIntro')}</p>
            </div>
            {committedDesign?.mode === 'create' ? (
              <Button variant="secondary" size="sm" className="mb-4" onClick={applyGeneratedCarton}>{t('packaging:input.useLast')}</Button>
            ) : null}
            <div className="grid gap-4 sm:grid-cols-2">
              <MaterialSelect key={exampleVersion} id="existingMaterial" label={t('packaging:input.currentMaterial')} current value={form.existingMaterial} materials={materials}
                error={submitted ? (currentNameError ? lt(currentNameError) : errors.existingMaterial) : undefined}
                onChange={(value, custom) => {
                  setField('existingMaterial', value)
                  if (!custom || !value) {
                    setField('existingThickness', '')
                  }
                }} />
              <label htmlFor="existingBasis" className="block text-sm font-medium">
                {t('packaging:input.where')}
                <select id="existingBasis" className="form-control mt-1.5" value={form.existingBasis}
                  aria-invalid={errors.existingBasis ? true : undefined}
                  aria-describedby={errors.existingBasis ? 'existing-basis-error' : undefined}
                  onChange={(event) => setField('existingBasis', event.target.value)}>
                  <option value="unspecified" disabled>{t('packaging:input.basisChoose')}</option>
                  <option value="internal">{t('packaging:input.basisInternal')}</option>
                  <option value="external">{t('packaging:input.basisExternal')}</option>
                </select>
                {errors.existingBasis ? <span id="existing-basis-error" className="mt-1 block text-sm text-danger">{errors.existingBasis}</span> : null}
              </label>
            </div>
            <div className="mt-4 grid items-end gap-4 sm:grid-cols-3">
              <Field label={t(`${side}.length`)} name="existingLength" unit="mm" value={form.existingLength} onChange={(v) => setField('existingLength', v)} error={errors.existingLength} />
              <Field label={t(`${side}.width`)} name="existingWidth" unit="mm" value={form.existingWidth} onChange={(v) => setField('existingWidth', v)} error={errors.existingWidth} />
              <Field label={t(`${side}.height`)} name="existingHeight" unit="mm" value={form.existingHeight} onChange={(v) => setField('existingHeight', v)} error={errors.existingHeight} />
            </div>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <Field label={t('packaging:input.currentCost')} name="existingUnitCost" unit="₹" placeholder="25" value={form.existingUnitCost} onChange={(v) => setField('existingUnitCost', v)} error={errors.existingUnitCost} />
              {corrugated && hasOutside ? thickness : null}
            </div>
          </section>
        ) : null}

        <section className="work-panel" aria-labelledby="requirements-heading">
          <div className="section-intro">
            <h2 id="requirements-heading">{t('packaging:input.requirementsTitle')}</h2>
            <p>{t('packaging:input.requirementsIntro')}</p>
          </div>
          <div className="grid items-end gap-4 sm:grid-cols-3">
            <label htmlFor="fragility" className="block text-sm font-medium">
              {t('packaging:input.protection')}
              <select id="fragility" className="form-control mt-1.5" value={form.fragility} onChange={(event) => setField('fragility', event.target.value)}>
                <option value="low">{t('packaging:input.levelLow')}</option>
                <option value="medium">{t('packaging:input.levelMedium')}</option>
                <option value="high">{t('packaging:input.levelHigh')}</option>
              </select>
            </label>
            <Field label={t('packaging:input.clearance')} name="clearance" unit="mm" placeholder={t('packaging:input.clearancePlaceholder')} value={form.clearance} onChange={(v) => setField('clearance', v)} error={errors.clearance} />
            <Field label={t('packaging:input.quantity')} name="quantity" inputMode="numeric" placeholder="100" value={form.quantity} onChange={(v) => setField('quantity', v)} error={errors.quantity} />
          </div>
          <p className="mt-4 text-sm leading-6 text-secondary">
            {t(redesign ? 'packaging:input.noteRedesign' : 'packaging:input.noteCreate')}
          </p>
          {form.fragility === 'high' ? <p className="mt-2 text-sm text-secondary">{t('packaging:input.fragileNote')}</p> : null}
          <details className="mt-4 border-t border-line pt-2" open={errors.existingThickness && !hasOutside ? true : undefined}>
            <summary className="flex min-h-11 cursor-pointer items-center text-sm font-medium text-emerald-deep">{t('packaging:input.advanced')}</summary>
            <p className="text-sm text-secondary">{t('packaging:input.boxStyle')}</p>
            {redesign && corrugated && form.existingBasis === 'internal' ? <div className="mt-3 max-w-xs">{thickness}</div> : null}
          </details>
        </section>
      </fieldset>

      {formError && submitted ? <p role="alert" className="text-sm text-danger">{t('packaging:input.failed')}</p> : null}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button type="submit" disabled={status === 'loading' || recommending} className="w-full sm:w-auto">
          {status === 'loading' || recommending ? <><LoaderCircle className="size-4 shrink-0 motion-safe:animate-spin" aria-hidden="true" /> {t('packaging:input.creating')}</> : t(redesign ? 'packaging:input.optimize' : 'packaging:input.generate')}
        </Button>
        <Button variant="ghost" disabled={status === 'loading'} onClick={() => {
          setSubmitted(false)
          setExampleVersion((version) => version + 1)
          resetExample(mode)
        }}>{t('packaging:input.sample')}</Button>
      </div>
    </form>
  )
}
