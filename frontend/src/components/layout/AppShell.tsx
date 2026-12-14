import { CalendarDays, ClipboardCheck, Dumbbell, Ellipsis, GraduationCap, Home, Layers, Library, LogOut, Monitor, Moon, Plus, Search, Settings, Sun, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router'

import { useLogout, useSubjects } from '@/api/hooks'
import { ImportDialog } from '@/features/plans/ImportDialog'
import { t } from '@/i18n'
import { useTheme, type Theme } from '@/lib/theme'
import { cn } from '@/lib/utils'

import { CommandPalette, ShortcutsDialog } from '../CommandPalette'
import { StudyTimerPill } from '../StudyTimer'
import { Dropdown, DropdownContent, DropdownItem, DropdownLabel, DropdownSeparator, DropdownTrigger, Kbd, ProgressRing, Tooltip } from '../ui/misc'

export function AppShell() {
  const [importOpen, setImportOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const navigate = useNavigate()

  // Global shortcuts: Ctrl/Cmd+K palette, "?" help, "/" search, "g h" / "g s" / "g p" navigation
  useEffect(() => {
    let pendingG = 0
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((v) => !v)
        return
      }
      const target = e.target as HTMLElement | null
      if (e.metaKey || e.ctrlKey || e.altKey || target?.closest('input, textarea, select, [contenteditable="true"], [role="dialog"]')) return
      if (e.key === '?') return setShortcutsOpen(true)
      if (e.key === '/') {
        e.preventDefault()
        return setPaletteOpen(true)
      }
      if (e.key === 'g') {
        pendingG = Date.now()
        return
      }
      if (pendingG && Date.now() - pendingG < 800) {
        pendingG = 0
        if (e.key === 'h') navigate('/')
        if (e.key === 's') navigate('/subjects')
        if (e.key === 'p') navigate('/practice')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navigate])

  return (
    <div className="flex min-h-dvh">
      <Sidebar onImport={() => setImportOpen(true)} onSearch={() => setPaletteOpen(true)} />
      <div className="flex min-w-0 flex-1 flex-col pb-[calc(3.5rem+env(safe-area-inset-bottom))] md:pb-0">
        <Outlet context={{ openImport: () => setImportOpen(true), openSearch: () => setPaletteOpen(true) }} />
      </div>
      <MobileNav onImport={() => setImportOpen(true)} onSearch={() => setPaletteOpen(true)} />
      <StudyTimerPill />
      <ImportDialog open={importOpen} onOpenChange={setImportOpen} />
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} onImport={() => setImportOpen(true)} onShortcuts={() => setShortcutsOpen(true)} />
      <ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
    </div>
  )
}

// The sidebar sits on the page ground, split from it by one rule. A row is active by its label
// alone in dark (muted to ink) and by a neutral pill in light; the hue stays on the subjects' data.
const navRow = 'flex h-8 items-center gap-2.5 rounded-md px-2 text-sm text-fg-muted transition-colors hover:bg-bg-sunken hover:text-fg'
const navRowActive = 'bg-bg-sunken font-medium text-fg dark:bg-transparent'

function Sidebar({ onImport, onSearch }: { onImport: () => void; onSearch: () => void }) {
  const { data: subjects } = useSubjects()
  return (
    <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r bg-bg print:hidden md:flex">
      <div className="flex items-center gap-2.5 px-4 pt-4 pb-3">
        <img src="/icon.svg" alt="" className="h-7 w-7 rounded-lg" />
        <span className="font-semibold tracking-tight">{t('app.name')}</span>
      </div>
      <div className="px-3 pb-3">
        <button
          onClick={onSearch}
          className="flex h-8 w-full items-center gap-2 rounded-full border border-line-strong px-3 text-left text-sm text-fg-subtle transition-colors hover:border-fg-subtle hover:text-fg-muted"
        >
          <Search className="h-4 w-4" />
          <span className="flex-1">{t('common.search')}</span>
          <Kbd>{t('palette.hint')}</Kbd>
        </button>
      </div>
      <nav className="flex flex-col gap-0.5 px-2" aria-label={t('nav.main')}>
        <SideLink to="/" icon={<Home className="h-4 w-4" />} label={t('nav.home')} end />
        <SideLink to="/study" icon={<GraduationCap className="h-4 w-4" />} label={t('nav.study')} />
        <SideLink to="/calendar" icon={<CalendarDays className="h-4 w-4" />} label={t('nav.calendar')} />
        <SideLink to="/exams" icon={<ClipboardCheck className="h-4 w-4" />} label={t('nav.exams')} />
      </nav>
      <p className="mt-6 pl-4 text-xs text-fg-subtle">{t('nav.learn')}</p>
      <nav className="mt-1 flex flex-col gap-0.5 px-2" aria-label={t('nav.learn')}>
        <SideLink to="/review" icon={<Layers className="h-4 w-4" />} label={t('cards.title')} />
        <SideLink to="/practice" icon={<Dumbbell className="h-4 w-4" />} label={t('practice.title')} />
      </nav>
      <div className="mt-6 flex items-center justify-between pr-3 pl-4 text-xs text-fg-subtle">
        <NavLink to="/subjects" end className={({ isActive }) => cn('transition-colors hover:text-fg', isActive && 'font-medium text-fg')}>
          {t('nav.subjects')}
        </NavLink>
        <Tooltip content={t('dashboard.importPlan')}>
          <button onClick={onImport} className="rounded-full p-1 transition-colors hover:bg-bg-sunken hover:text-fg" aria-label={t('dashboard.importPlan')}>
            <Plus className="h-3.5 w-3.5" />
          </button>
        </Tooltip>
      </div>
      <nav className="scrollbar-thin mt-1 flex flex-1 flex-col gap-0.5 overflow-y-auto px-2" aria-label={t('nav.subjects')}>
        {subjects?.map((s) => (
          <NavLink key={s.id} to={`/subjects/${s.id}`} className={({ isActive }) => cn(navRow, isActive && navRowActive)}>
            <ProgressRing value={s.progress?.percent ?? 0} size={18} stroke={2.5} color={s.color} />
            <span className="truncate">{s.name}</span>
          </NavLink>
        ))}
      </nav>
      <div className="border-t p-2">
        <UserMenu>
          <button className={cn(navRow, 'w-full')}>
            <Settings className="h-4 w-4" />
            {t('nav.settings')}
          </button>
        </UserMenu>
      </div>
    </aside>
  )
}

function SideLink({ to, icon, label, end }: { to: string; icon: React.ReactNode; label: string; end?: boolean }) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => cn(navRow, isActive && navRowActive)}>
      {icon}
      {label}
    </NavLink>
  )
}

/** Phone: four destinations and "More" (search, calendar, practice, subjects, import, theme, settings, log out). */
function MobileNav({ onImport, onSearch }: { onImport: () => void; onSearch: () => void }) {
  const item = 'flex min-w-0 flex-1 flex-col items-center justify-center gap-0.5 py-1.5 text-[11px] font-medium text-fg-subtle transition-colors'
  const link = ({ isActive }: { isActive: boolean }) => cn(item, isActive && 'text-fg')
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 flex border-t bg-bg px-1 pb-[env(safe-area-inset-bottom)] print:hidden md:hidden" aria-label={t('nav.main')}>
      <NavLink to="/" end className={link}>
        <Home className="h-5 w-5" />
        {t('nav.home')}
      </NavLink>
      <NavLink to="/study" className={link}>
        <GraduationCap className="h-5 w-5" />
        {t('nav.study')}
      </NavLink>
      <NavLink to="/exams" className={link}>
        <ClipboardCheck className="h-5 w-5" />
        {t('nav.exams')}
      </NavLink>
      <NavLink to="/review" className={link}>
        <Layers className="h-5 w-5" />
        {t('cards.short')}
      </NavLink>
      <UserMenu align="end" onImport={onImport} onSearch={onSearch}>
        <button className={item}>
          <Ellipsis className="h-5 w-5" />
          {t('common.more')}
        </button>
      </UserMenu>
    </nav>
  )
}

/** Theme, settings and log out behind any trigger; on the phone it also carries search and import. */
export function UserMenu({ children, align = 'start', onImport, onSearch }: { children: React.ReactNode; align?: 'start' | 'end'; onImport?: () => void; onSearch?: () => void }) {
  const [theme, setTheme] = useTheme()
  const logout = useLogout()
  const navigate = useNavigate()
  const options: { value: Theme; label: string; icon: React.ReactNode }[] = [
    { value: 'light', label: t('nav.light'), icon: <Sun className="h-4 w-4" /> },
    { value: 'dark', label: t('nav.dark'), icon: <Moon className="h-4 w-4" /> },
    { value: 'system', label: t('nav.system'), icon: <Monitor className="h-4 w-4" /> },
  ]
  return (
    <Dropdown>
      <DropdownTrigger asChild>{children}</DropdownTrigger>
      <DropdownContent align={align}>
        {onSearch && (
          <DropdownItem onSelect={onSearch}>
            <Search className="h-4 w-4" />
            {t('common.search')}
          </DropdownItem>
        )}
        {onSearch && (
          <DropdownItem onSelect={() => navigate('/calendar')}>
            <CalendarDays className="h-4 w-4" />
            {t('nav.calendar')}
          </DropdownItem>
        )}
        {onSearch && (
          <DropdownItem onSelect={() => navigate('/practice')}>
            <Dumbbell className="h-4 w-4" />
            {t('practice.title')}
          </DropdownItem>
        )}
        {onSearch && (
          <DropdownItem onSelect={() => navigate('/subjects')}>
            <Library className="h-4 w-4" />
            {t('nav.subjects')}
          </DropdownItem>
        )}
        {onImport && (
          <DropdownItem onSelect={onImport}>
            <Upload className="h-4 w-4" />
            {t('dashboard.importPlan')}
          </DropdownItem>
        )}
        {(onSearch || onImport) && <DropdownSeparator />}
        <DropdownLabel>{t('nav.theme')}</DropdownLabel>
        {options.map((o) => (
          <DropdownItem key={o.value} onSelect={() => setTheme(o.value)} className={cn(theme !== o.value && 'text-fg-muted')}>
            {o.icon}
            {o.label}
            {theme === o.value && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-fg" aria-hidden />}
          </DropdownItem>
        ))}
        <DropdownSeparator />
        <DropdownItem onSelect={() => navigate('/settings')}>
          <Settings className="h-4 w-4" />
          {t('settings.title')}
        </DropdownItem>
        <DropdownItem onSelect={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}>
          <LogOut className="h-4 w-4" />
          {t('nav.logout')}
        </DropdownItem>
      </DropdownContent>
    </Dropdown>
  )
}

/**
 * The page's top bar: the screen's one h1, an optional second line and its real actions.
 * `width` is the page's column, so the title and the content below share one left and right edge.
 */
export function PageHeader({ title, subtitle, actions, back, children, width = 'max-w-6xl' }: { title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; back?: React.ReactNode; children?: React.ReactNode; width?: string }) {
  return (
    <header className="sticky top-0 z-20 border-b bg-bg">
      <div className={cn('mx-auto flex min-h-16 items-center gap-3 px-4 py-2.5 md:px-6', width)}>
        {back}
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-lg leading-tight font-semibold tracking-tight md:text-xl">{title}</h1>
          {subtitle && <div className="mt-0.5 truncate text-xs text-fg-muted md:text-sm">{subtitle}</div>}
        </div>
        {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
      </div>
      {children}
    </header>
  )
}
