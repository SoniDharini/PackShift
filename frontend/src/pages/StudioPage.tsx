import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell.tsx'
import { DesignCanvas } from '../components/studio/DesignCanvas.tsx'
import { InputPanel } from '../components/studio/InputPanel.tsx'
import { SpecPanel } from '../components/studio/SpecPanel.tsx'
import type { AutoResult } from '../services/optimizationService.ts'
import { useDesign } from '../state/DesignContext.tsx'
import type { Mode } from '../types/packaging.ts'

export function StudioPage() {
  const [params] = useSearchParams()
  const { mode } = useDesign()
  const routeMode = params.get('flow')
  const workflow = routeMode === 'create' || routeMode === 'redesign' ? routeMode : mode
  return <StudioFlow key={workflow} workflow={workflow} />
}

function StudioFlow({ workflow }: { workflow: Mode }) {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const [recommendation, setRecommendation] = useState<AutoResult | null>(null)
  const active = useRef(false)
  const { setMode, committedDesign, liveDesign } = useDesign()
  const routeView = params.get('view')
  const showResult = routeView === 'result' && committedDesign?.mode === workflow
  const title = t(workflow === 'create' ? 'nav.create' : 'nav.redesign')
  const pageTitle = t(workflow === 'create' ? 'title.create' : 'title.redesign')

  useEffect(() => {
    active.current = true
    setMode(workflow)
    return () => { active.current = false }
  }, [setMode, workflow])

  useEffect(() => { document.title = pageTitle }, [pageTitle])

  useEffect(() => {
    const main = document.getElementById('main')
    if (main) {
      main.scrollTop = 0
      main.focus({ preventScroll: true })
    }
  }, [workflow, showResult])

  const edit = () => setParams({ flow: workflow })

  return (
    <AppShell title={title}>
      <div className="work-page">
        <div hidden={showResult} className={showResult ? undefined : 'space-y-6'}>
          <InputPanel mode={workflow} onGenerated={(next) => {
            if (!active.current) return
            setRecommendation(next)
            setParams({ flow: workflow, view: 'result' })
          }} />
          {liveDesign && !showResult ? <DraftPreview /> : null}
        </div>
        {showResult ? <SpecPanel onEdit={edit} recommendation={recommendation} /> : null}
      </div>
    </AppShell>
  )
}

function DraftPreview() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <details className="overflow-hidden rounded-xl border border-line bg-white" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="min-h-11 cursor-pointer px-4 py-3 text-sm font-medium">{t('packaging:input.previewDraft')}</summary>
      {open ? <DesignCanvas /> : null}
    </details>
  )
}
