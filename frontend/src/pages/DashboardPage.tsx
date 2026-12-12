import { ArrowRight, Box, PackageCheck, type LucideIcon } from 'lucide-react'
import { useEffect } from 'react'
import { AppShell } from '../components/layout/AppShell.tsx'
import { ButtonLink } from '../components/ui/Button.tsx'
import { formatDims } from '../lib/format.ts'
import { useDesign } from '../state/DesignContext.tsx'
import type { Mode } from '../types/packaging.ts'

export function DashboardPage() {
  const { committedDesign: design, generatedAt } = useDesign()
  useEffect(() => { document.title = 'Overview — PackShift' }, [])
  const resultUrl = design ? `/studio?flow=${design.mode}&view=result` : ''
  return (
    <AppShell title="Overview">
      <div className="work-page">
        <header className="border-b border-line pb-5">
          <h2 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">Welcome to PackShift</h2>
          <p className="mt-2 text-sm leading-6 text-secondary">Create smarter packaging, reduce costs and minimize waste.</p>
        </header>
        <section aria-labelledby="quick-actions">
          <h2 id="quick-actions" className="mb-3 text-sm font-semibold">Quick actions</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <WorkflowCard icon={Box} mode="create" title="Create New Packaging" description="Find the right packaging size for your product." action="Create Packaging" />
            <WorkflowCard icon={PackageCheck} mode="redesign" title="Redesign Existing Packaging" description="Improve your existing packaging and reduce unnecessary waste." action="Redesign Packaging" />
          </div>
        </section>
        <section className="work-panel" aria-labelledby="recent-designs">
          <div className="section-intro">
            <h2 id="recent-designs">Recent designs</h2>
            {design ? <p>Last design in this session. Designs are not saved after a refresh.</p> : null}
          </div>
          {design ? (
            <>
              <table className="hidden w-full table-fixed text-left text-sm lg:table">
                <thead className="border-y border-line bg-cream text-secondary">
                  <tr>{['Product name', 'Packaging type', 'Outside size', 'Status', 'Last updated', 'Design'].map((label) => <th key={label} scope="col" className="px-2 py-2 font-medium">{label}</th>)}</tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="break-words px-2 py-3 font-semibold">{design.productName}</td>
                    <td className="px-2 py-3">{design.mode === 'create' ? 'New box' : 'Redesign'}</td>
                    <td className="px-2 py-3 tabular-nums">{formatDims(design.external)}</td>
                    <td className="px-2 py-3">Estimate</td>
                    <td className="px-2 py-3"><time dateTime={generatedAt}>{new Date(generatedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</time></td>
                    <td className="px-2 py-3"><ButtonLink to={resultUrl} size="sm" variant="secondary">View</ButtonLink></td>
                  </tr>
                </tbody>
              </table>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4 lg:hidden">
                <div className="min-w-0">
                  <p className="break-words text-sm font-semibold">{design.productName}</p>
                  <p className="mt-1 text-sm text-secondary">{design.mode === 'create' ? 'New box' : 'Redesign'} · {formatDims(design.external)} outside</p>
                </div>
                <ButtonLink to={resultUrl} variant="secondary">View Design</ButtonLink>
              </div>
            </>
          ) : <p className="text-sm leading-6 text-secondary">No packaging designs yet. Create your first packaging design to get started.</p>}
        </section>
      </div>
    </AppShell>
  )
}

function WorkflowCard({ icon: Icon, mode, title, description, action }: { icon: LucideIcon; mode: Mode; title: string; description: string; action: string }) {
  return (
    <article className="work-panel flex flex-col items-start">
      <span className="mb-3 grid size-9 place-items-center rounded-lg bg-green-50 text-emerald-deep"><Icon className="size-5" aria-hidden="true" /></span>
      <h3 className="font-display text-lg font-semibold">{title}</h3>
      <p className="mt-1 flex-1 text-sm leading-6 text-secondary">{description}</p>
      <ButtonLink to={`/studio?flow=${mode}`} className="mt-4 w-full sm:w-auto">{action}<ArrowRight className="size-4" aria-hidden="true" /></ButtonLink>
    </article>
  )
}
