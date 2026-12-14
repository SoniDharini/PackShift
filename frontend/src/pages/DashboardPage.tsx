import { ArrowRight, Box, MapPin, PackageCheck, type LucideIcon } from 'lucide-react'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { AppShell } from '../components/layout/AppShell.tsx'
import { ButtonLink } from '../components/ui/Button.tsx'
import { formatDims } from '../lib/format.ts'
import { useDesign } from '../state/DesignContext.tsx'

export function DashboardPage() {
  const { t } = useTranslation()
  const { committedDesign: design, generatedAt } = useDesign()
  const title = t('title.overview')
  useEffect(() => { document.title = title }, [title])
  const resultUrl = design ? `/studio?flow=${design.mode}&view=result` : ''
  const columns = ['product', 'type', 'size', 'status', 'updated', 'design'] as const
  return (
    <AppShell title={t('nav.overview')}>
      <div className="work-page">
        <header className="border-b border-line pb-5">
          <h2 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">{t('dashboard:welcome')}</h2>
          <p className="mt-2 text-sm leading-6 text-secondary">{t('dashboard:tagline')}</p>
        </header>
        <section aria-labelledby="quick-actions">
          <h2 id="quick-actions" className="mb-3 text-sm font-semibold">{t('dashboard:quick')}</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <WorkflowCard icon={Box} to="/studio?flow=create" title={t('dashboard:create.title')} description={t('dashboard:create.description')} action={t('actions.createPackaging')} />
            <WorkflowCard icon={PackageCheck} to="/studio?flow=redesign" title={t('dashboard:redesign.title')} description={t('dashboard:redesign.description')} action={t('actions.redesignPackaging')} />
            <WorkflowCard icon={MapPin} to="/vendors" title={t('dashboard:vendors.title')} description={t('dashboard:vendors.description')} action={t('dashboard:vendors.action')} secondary />
          </div>
        </section>
        <section className="work-panel" aria-labelledby="recent-designs">
          <div className="section-intro">
            <h2 id="recent-designs">{t('dashboard:recent')}</h2>
            {design ? <p>{t('dashboard:recentNote')}</p> : null}
          </div>
          {design ? (
            <>
              <table className="hidden w-full table-fixed text-left text-sm lg:table">
                <thead className="border-y border-line bg-cream text-secondary">
                  <tr>{columns.map((key) => <th key={key} scope="col" className="px-2 py-2 font-medium">{t(`dashboard:columns.${key}`)}</th>)}</tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="break-words px-2 py-3 font-semibold">{design.productName}</td>
                    <td className="px-2 py-3">{t(`dashboard:type.${design.mode}`)}</td>
                    <td className="px-2 py-3 tabular-nums">{formatDims(design.external)}</td>
                    <td className="px-2 py-3">{t('dashboard:estimate')}</td>
                    <td className="px-2 py-3"><time dateTime={generatedAt}>{new Date(generatedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</time></td>
                    <td className="px-2 py-3"><ButtonLink to={resultUrl} size="sm" variant="secondary">{t('dashboard:view')}</ButtonLink></td>
                  </tr>
                </tbody>
              </table>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4 lg:hidden">
                <div className="min-w-0">
                  <p className="break-words text-sm font-semibold">{design.productName}</p>
                  <p className="mt-1 text-sm text-secondary">{t(`dashboard:type.${design.mode}`)} · {t('dashboard:outside', { size: formatDims(design.external) })}</p>
                </div>
                <ButtonLink to={resultUrl} variant="secondary">{t('dashboard:viewDesign')}</ButtonLink>
              </div>
            </>
          ) : <p className="text-sm leading-6 text-secondary">{t('dashboard:empty')}</p>}
        </section>
      </div>
    </AppShell>
  )
}

function WorkflowCard({ icon: Icon, to, title, description, action, secondary = false }: { icon: LucideIcon; to: string; title: string; description: string; action: string; secondary?: boolean }) {
  return (
    <article className="work-panel flex flex-col items-start">
      <span className="mb-3 grid size-9 place-items-center rounded-lg bg-green-50 text-emerald-deep"><Icon className="size-5" aria-hidden="true" /></span>
      <h3 className="font-display text-lg font-semibold">{title}</h3>
      <p className="mt-1 flex-1 text-sm leading-6 text-secondary">{description}</p>
      <ButtonLink to={to} variant={secondary ? 'secondary' : 'primary'} className="mt-4 w-full sm:w-auto">{action}<ArrowRight className="size-4 shrink-0" aria-hidden="true" /></ButtonLink>
    </article>
  )
}
