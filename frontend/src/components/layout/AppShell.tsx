import { Box, Boxes, CircleDollarSign, LayoutDashboard, Menu, PackageCheck, PanelLeftClose, PanelLeftOpen, X } from 'lucide-react'
import { useId, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { cn } from '../../lib/cn.ts'
import { useDesign } from '../../state/DesignContext.tsx'
import { Logo } from '../brand/Logo.tsx'

const links = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/studio?flow=create', label: 'Create Packaging', flow: 'create', icon: Box },
  { to: '/studio?flow=redesign', label: 'Redesign Packaging', flow: 'redesign', icon: PackageCheck },
  { to: '/cost', label: 'Cost Optimization', icon: CircleDollarSign },
  { to: '/optimise', label: 'Material Optimization', icon: Boxes },
] as const

export function AppShell({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const menuId = useId()
  const menuButton = useRef<HTMLButtonElement>(null)
  const { mode } = useDesign()
  const [params] = useSearchParams()
  const location = useLocation()
  const flow = params.get('flow') ?? (location.pathname === '/studio' ? mode : '')

  const itemClass = (active: boolean) =>
    cn(
      'flex h-11 items-center gap-3 rounded-xl px-3 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-deep',
      active ? 'bg-[#DCFCE7] text-emerald-deep' : 'text-secondary hover:bg-white hover:text-forest',
      collapsed && 'lg:justify-center lg:px-0',
    )

  const nav = (compact: boolean) => (
    <nav className="flex flex-1 flex-col gap-1" aria-label="Workspace">
      {links.map(({ icon: Icon, ...link }) => {
        const active = 'flow' in link ? location.pathname === '/studio' && link.flow === flow : location.pathname === link.to
        return (
        <Link
          key={link.to}
          to={link.to}
          aria-current={active ? 'page' : undefined}
          title={compact ? link.label : undefined}
          onClick={() => setOpen(false)}
          className={itemClass(active)}
        >
          <Icon className="size-4 shrink-0" aria-hidden="true" />
          <span className={cn(compact && 'sr-only')}>{link.label}</span>
        </Link>
        )
      })}
    </nav>
  )

  return (
    <div className="flex h-dvh overflow-hidden bg-cream text-forest">
      <aside className={cn('hidden h-full shrink-0 flex-col border-r border-line bg-white lg:flex', collapsed ? 'w-16' : 'w-56')}>
        <div className="flex h-16 shrink-0 items-center border-b border-line px-4">
          {collapsed ? <Link to="/" aria-label="PackShift overview" className="grid size-8 place-items-center text-emerald-deep"><Box className="size-5" aria-hidden="true" /></Link> : <Logo />}
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 py-4">{nav(collapsed)}</div>
        <div className="border-t border-line p-3">
          <button
            type="button"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            onClick={() => setCollapsed((value) => !value)}
            className="flex h-11 w-full items-center justify-center gap-2 rounded-xl text-sm font-medium text-secondary hover:bg-cream hover:text-forest"
          >
            {collapsed ? <PanelLeftOpen className="h-4 w-4" aria-hidden="true" /> : <PanelLeftClose className="h-4 w-4" aria-hidden="true" />}
            <span className={cn(collapsed && 'sr-only')}>Collapse sidebar</span>
          </button>
          <p className={cn('px-2 pt-3 text-xs leading-5 text-secondary', collapsed && 'sr-only')}>
            A planning estimate, not a manufacturing specification.
          </p>
        </div>
      </aside>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col" onKeyDown={(event) => {
        if (open && event.key === 'Escape') {
          setOpen(false)
          menuButton.current?.focus()
        }
      }}>
        <header className="shrink-0 border-b border-line bg-white">
          <div className="mx-auto flex min-h-16 w-full max-w-6xl items-center gap-3 px-4 py-2 sm:px-6 lg:px-8">
          <button
            ref={menuButton}
            type="button"
            className="grid size-11 shrink-0 place-items-center rounded-lg border border-line lg:hidden"
            aria-label={open ? 'Close menu' : 'Open menu'}
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? <X className="size-4" aria-hidden="true" /> : <Menu className="size-4" aria-hidden="true" />}
          </button>
          <div className="min-w-0">
            <h1 className="font-display text-base font-semibold tracking-tight">{title}</h1>
            {description ? <p className="text-sm text-secondary">{description}</p> : null}
          </div>
          </div>
        </header>
        <div id={menuId} hidden={!open} className="max-h-[55dvh] shrink-0 overflow-auto border-b border-line bg-white p-3 lg:hidden">
          {nav(false)}
        </div>
        <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  )
}
