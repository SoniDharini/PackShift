import {
  Download,
  Eye,
  Grid3x3,
  LoaderCircle,
  Maximize2,
  Minimize2,
  Move3d,
  PenLine,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { buildDieline } from '../../lib/dieline.ts'
import { buildDimensions } from '../../lib/drawings.ts'
import { downloadSvg, type VectorDrawing } from '../../lib/svg.ts'
import { formatDims, formatNumber, slugify } from '../../lib/format.ts'
import { centredPlacement, statedPackTooSmall } from '../../lib/sceneLayout.ts'
import { cn } from '../../lib/cn.ts'
import { useDesign } from '../../state/DesignContext.tsx'
import type { PackagingDesign } from '../../types/packaging.ts'
import type { CameraView, PackagingSceneHandle, ShadeMode } from './PackagingScene.tsx'

const PackagingScene = lazy(() => import('./PackagingScene.tsx'))

type Sheet = '3d' | 'dieline' | 'dimensions'

function VectorStage({ drawing, zoom }: { drawing: VectorDrawing; zoom: number }) {
  return (
    <div className="relative h-full overflow-auto">
      <svg
        viewBox={drawing.viewBox}
        role="img"
        aria-label={drawing.label}
        className="mx-auto h-auto max-w-none"
        style={{ width: `${Math.round(zoom * 100)}%` }}
        dangerouslySetInnerHTML={{ __html: drawing.inner }}
      />
    </div>
  )
}

export function DesignCanvas({ committed = false }: { committed?: boolean }) {
  const { t } = useTranslation()
  const { liveDesign, committedDesign, status, isDirty } = useDesign()
  const shown: PackagingDesign | null = committed ? committedDesign : liveDesign
  const [sheet, setSheet] = useState<Sheet>('3d')
  const [cameraView, setCameraView] = useState<CameraView>('iso')
  const [viewSignal, setViewSignal] = useState(0)
  const [shade, setShade] = useState<ShadeMode>('solid')
  const [showOutline, setShowOutline] = useState(true)
  const [svgZoom, setSvgZoom] = useState(1)
  const [fullscreen, setFullscreen] = useState(false)
  const frameRef = useRef<HTMLDivElement>(null)
  const sceneRef = useRef<PackagingSceneHandle>(null)
  const rawId = useId().replace(/:/g, '')
  const placement = shown ? centredPlacement(shown.product, shown.internal, shown.external) : null
  const dieline = useMemo(() => (shown ? buildDieline(shown, `${rawId}d`) : null), [shown, rawId])
  const dimensions = useMemo(() => (shown ? buildDimensions(shown, `${rawId}m`) : null), [shown, rawId])

  useEffect(() => {
    const onChange = () => setFullscreen(document.fullscreenElement === frameRef.current)
    document.addEventListener('fullscreenchange', onChange)
    return () => document.removeEventListener('fullscreenchange', onChange)
  }, [])

  const chooseView = (view: CameraView) => {
    setCameraView(view)
    setViewSignal((value) => value + 1)
  }

  const zoom = (direction: 'in' | 'out') => {
    if (sheet === '3d') sceneRef.current?.zoomBy(direction === 'in' ? 0.82 : 1.18)
    else setSvgZoom((value) => Math.min(2.2, Math.max(0.7, Math.round((value + (direction === 'in' ? 0.15 : -0.15)) * 100) / 100)))
  }

  const reset = () => {
    setCameraView('iso')
    setViewSignal((value) => value + 1)
    setSvgZoom(1)
    setShade('solid')
  }

  const toggleFullscreen = () => {
    const node = frameRef.current
    if (!node) return
    if (document.fullscreenElement) void document.exitFullscreen()
    else void node.requestFullscreen()
  }

  const download = () => {
    if (!shown) return
    const drawing = sheet === 'dimensions' ? dimensions : dieline
    if (!drawing) return
    const kind = sheet === 'dimensions' ? 'dimensions' : 'dieline'
    downloadSvg(`packshift-${slugify(shown.productName)}-${kind}.svg`, drawing)
  }

  return (
    <div ref={frameRef} className="flex min-h-[26rem] flex-col bg-[#F3F5F0] fullscreen:h-full">
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-white/95 px-3 py-2">
        <div className="flex rounded-lg bg-cream p-1" role="tablist" aria-label={t('packaging:canvas.views')}>
          {(
            [
              ['3d', 'tab3d', Move3d],
              ['dieline', 'tab2d', PenLine],
              ['dimensions', 'tabDimensions', Grid3x3],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={sheet === id}
              onClick={() => setSheet(id)}
              className={cn(
                'inline-flex min-h-10 items-center gap-1.5 rounded-md px-2 py-1 text-xs font-semibold sm:px-2.5',
                sheet === id ? 'bg-white text-forest shadow-sm' : 'text-secondary hover:text-forest',
              )}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              {t(`packaging:canvas.${label}`)}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-1 sm:ml-auto">
          <IconButton label={t('packaging:canvas.zoomOut')} onClick={() => zoom('out')}><ZoomOut className="h-4 w-4" /></IconButton>
          <IconButton label={t('packaging:canvas.zoomIn')} onClick={() => zoom('in')}><ZoomIn className="h-4 w-4" /></IconButton>
          <IconButton label={t('packaging:canvas.reset')} onClick={reset}><RotateCcw className="h-4 w-4" /></IconButton>
          <button type="button" onClick={download} disabled={!shown} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 text-xs font-semibold disabled:opacity-40">
            <Download className="size-4 shrink-0" aria-hidden="true" /> {t('packaging:canvas.download')}
          </button>
        </div>
        <details className="w-full border-t border-line text-sm">
          <summary className="cursor-pointer py-2 font-medium">{t('packaging:canvas.more')}</summary>
          <div className="flex flex-wrap items-center gap-1 pb-1">
          {sheet === '3d' ? <>
          <div className="flex flex-wrap rounded-lg bg-cream p-1" role="group" aria-label={t('packaging:canvas.camera')}>
            {(
              [
                ['iso', 'iso'],
                ['front', 'front'],
                ['top', 'top'],
                ['side', 'side'],
              ] as const
            ).map(([view, label]) => (
              <button
                key={view}
                type="button"
                aria-pressed={cameraView === view}
                onClick={() => chooseView(view)}
                className={cn(
                  'min-h-8 rounded-md px-2.5 text-xs font-semibold',
                  cameraView === view ? 'bg-white text-forest shadow-sm' : 'text-secondary hover:text-forest',
                )}
              >
                {t(`packaging:canvas.${label}`)}
              </button>
            ))}
          </div>
              {(
                [
                  ['solid', 'solid'],
                  ['ghost', 'ghost'],
                  ['wire', 'wire'],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={shade === id}
                  onClick={() => setShade(id)}
                  className={cn(
                    'min-h-8 rounded-lg px-2.5 text-xs font-semibold',
                    shade === id ? 'bg-white text-forest shadow-sm' : 'text-secondary hover:bg-white',
                  )}
                >
                  {t(`packaging:canvas.${label}`)}
                </button>
              ))}
              {shown?.mode === 'redesign' ? (
                <button
                  type="button"
                  aria-pressed={showOutline}
                  onClick={() => {
                    setShowOutline((value) => !value)
                    setViewSignal((value) => value + 1)
                  }}
                  className={cn(
                    'inline-flex min-h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold',
                    showOutline ? 'bg-white text-forest shadow-sm' : 'text-secondary hover:bg-white',
                  )}
                >
                  <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                  {t('packaging:canvas.existing')}
                </button>
              ) : null}
          </> : null}
          <IconButton label={t(fullscreen ? 'packaging:canvas.exitFullscreen' : 'packaging:canvas.fullscreen')} onClick={toggleFullscreen}>
            {fullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </IconButton>
          </div>
        </details>
      </div>
      <div className={cn('relative h-72 min-h-0 flex-1 overflow-hidden sm:h-96', sheet === '3d' ? 'technical-grid' : 'bg-[#F7F8F4]')}>
        <span className="pointer-events-none absolute left-3 top-3 z-10 h-4 w-4 border-l border-t border-forest/25" />
        <span className="pointer-events-none absolute right-3 top-3 z-10 h-4 w-4 border-r border-t border-forest/25" />
        <span className="pointer-events-none absolute bottom-3 left-3 z-10 h-4 w-4 border-b border-l border-forest/25" />
        <span className="pointer-events-none absolute bottom-3 right-3 z-10 h-4 w-4 border-b border-r border-forest/25" />
        {shown && sheet === '3d' && !committed ? (
          <div className="pointer-events-none absolute left-5 top-5 z-10 hidden max-w-[16rem] sm:block">
            <p className="font-display text-sm font-semibold">{shown.productName}</p>
            <p className="text-xs text-secondary">{t('packaging:canvas.product', { size: formatDims(shown.product) })}</p>
            <p className="text-xs text-secondary">{t('packaging:canvas.internal', { size: formatDims(shown.internal) })}</p>
            <p className="text-xs text-secondary">{t('packaging:canvas.outer', { size: formatDims(shown.external) })}</p>
            <p className="text-xs text-secondary">
              {t('packaging:canvas.clearance', { values: placement ? `${formatNumber(placement.clearanceMm.l)} / ${formatNumber(placement.clearanceMm.w)} / ${formatNumber(placement.clearanceMm.h)} mm` : '' })}
            </p>
            {shown.existing && statedPackTooSmall(shown.product, shown.existing.size) ? (
              <p className="mt-1 text-xs text-danger">{t('packaging:canvas.tooSmall')}</p>
            ) : null}
            {isDirty ? <p className="mt-1 text-xs text-secondary">{t('packaging:canvas.draft')}</p> : null}
          </div>
        ) : null}
        {sheet === '3d' && shown ? (
          <div className={cn('absolute inset-0', 'cursor-grab active:cursor-grabbing')}>
            <Suspense
              fallback={
                <div className="grid h-full place-items-center text-sm text-secondary">
                  <span className="inline-flex items-center gap-2">
                    <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />
                    {t('packaging:canvas.preparing')}
                  </span>
                </div>
              }
            >
              <PackagingScene
                imperativeRef={sceneRef}
                design={shown}
                shade={shade}
                cameraView={cameraView}
                viewSignal={viewSignal}
                showDimensions
                showOutline={showOutline && shown.mode === 'redesign'}
              />
            </Suspense>
          </div>
        ) : null}
        {sheet === 'dieline' && dieline ? <VectorStage drawing={dieline} zoom={svgZoom} /> : null}
        {sheet === 'dimensions' && dimensions ? <VectorStage drawing={dimensions} zoom={svgZoom} /> : null}
        {status === 'loading' ? (
          <div className="absolute inset-0 z-20 grid place-items-center bg-white/55 backdrop-blur-[1px]">
            <div className="flex items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3 text-sm shadow-card">
              <LoaderCircle className="h-4 w-4 animate-spin text-emerald-deep" aria-hidden="true" />
              {t('packaging:canvas.calculating')}
            </div>
          </div>
        ) : null}
        {sheet === '3d' ? (
          <p className="pointer-events-none absolute bottom-4 left-5 z-10 text-[11px] text-secondary">{t('packaging:canvas.hint')}</p>
        ) : null}
      </div>
    </div>
  )
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      className="grid h-10 w-10 place-items-center rounded-lg text-forest hover:bg-cream"
    >
      {children}
    </button>
  )
}
