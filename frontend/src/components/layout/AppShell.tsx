import { Box, Boxes, CircleDollarSign, LayoutDashboard, MapPin, Menu, PackageCheck, PanelLeftClose, PanelLeftOpen, X } from 'lucide-react'
import { useId, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { cn } from '../../lib/cn.ts'
import { useDesign } from '../../state/DesignContext.tsx'
import { Logo } from '../brand/Logo.tsx'
import { LanguageSelector } from '../LanguageSelector.tsx'

const links = [
  { to: '/', label: 'nav.overview', icon: LayoutDashboard },
  { to: '/studio?flow=create', label: 'nav.create', flow: 'create', icon: Box },
  { to: '/studio?flow=redesign', label: 'nav.redesign', flow: 'redesign', icon: PackageCheck },
  { to: '/cost', label: 'nav.cost', icon: CircleDollarSign },
  { to: '/optimise', label: 'nav.material', icon: Boxes },
  { to: '/vendors', label: 'nav.vendors', icon: MapPin },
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
  const { t } = useTranslation()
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
      'flex min-h-11 items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium leading-5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-deep',
      active ? 'bg-[#DCFCE7] text-emerald-deep' : 'text-secondary hover:bg-white hover:text-forest',
      collapsed && 'lg:justify-center lg:px-0',
    )

  const nav = (compact: boolean) => (
    <nav className="flex flex-1 flex-col gap-1" aria-label={t('nav.workspace')}>
      {links.map(({ icon: Icon, ...link }) => {
        const active = 'flow' in link ? location.pathname === '/studio' && link.flow === flow : location.pathname === link.to
        return (
        <Link
          key={link.to}
          to={link.to}
          aria-current={active ? 'page' : undefined}
          title={compact ? t(link.label) : undefined}
          onClick={() => setOpen(false)}
          className={itemClass(active)}
        >
          <Icon className="size-4 shrink-0" aria-hidden="true" />
          <span className={cn('min-w-0 break-words', compact && 'sr-only')}>{t(link.label)}</span>
        </Link>
        )
      })}
    </nav>
  )

  return (
    <div className="flex h-dvh overflow-hidden bg-cream text-forest">
      <aside className={cn('hidden h-full shrink-0 flex-col border-r border-line bg-white lg:flex', collapsed ? 'w-16' : 'w-56')}>
        <div className="flex h-16 shrink-0 items-center border-b border-line px-4">
          {collapsed ? <Link to="/" aria-label={t('nav.home')} className="grid size-8 place-items-center text-emerald-deep"><Box className="size-5" aria-hidden="true" /></Link> : <Logo />}
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 py-4">{nav(collapsed)}</div>
        <div className="border-t border-line p-3">
          <button
            type="button"
            aria-label={collapsed ? t('nav.expand') : t('nav.collapse')}
            onClick={() => setCollapsed((value) => !value)}
            className="flex min-h-11 w-full items-center justify-center gap-2 rounded-xl py-1 text-sm font-medium text-secondary hover:bg-cream hover:text-forest"
          >
            {collapsed ? <PanelLeftOpen className="h-4 w-4" aria-hidden="true" /> : <PanelLeftClose className="h-4 w-4" aria-hidden="true" />}
            <span className={cn(collapsed && 'sr-only')}>{t('nav.collapse')}</span>
          </button>
          <p className={cn('px-2 pt-3 text-xs leading-5 text-secondary', collapsed && 'sr-only')}>
            {t('shell.estimateNote')}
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
            aria-label={open ? t('nav.closeMenu') : t('nav.openMenu')}
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? <X className="size-4" aria-hidden="true" /> : <Menu className="size-4" aria-hidden="true" />}
          </button>
          <div className="min-w-0 flex-1">
            <h1 className="font-display text-base font-semibold tracking-tight">{title}</h1>
            {description ? <p className="text-sm text-secondary">{description}</p> : null}
          </div>
          <LanguageSelector />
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
