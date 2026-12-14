import { ArrowLeft, CalendarClock, CalendarDays, CircleCheck, Download, ListTree, MoreHorizontal, Pause, Pencil, Play, Sigma, Trash2, Upload, Waypoints } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { useDeletePlan, usePlan, useSetStatus, useUpdatePlan } from '@/api/hooks'
import { exportUrl } from '@/api/hooks'
import type { Status } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Badge, Dropdown, DropdownContent, DropdownItem, DropdownLabel, DropdownSeparator, DropdownTrigger, ProgressBar, Spinner } from '@/components/ui/misc'
import { FormulaSheet } from '@/features/formulas/FormulaSheet'
import { ImportDialog } from '@/features/plans/ImportDialog'
import { NodePanel } from '@/features/plans/NodePanel'
import { OutlineView } from '@/features/plans/OutlineView'
import { PlanEditDialog } from '@/features/plans/PlanEditDialog'
import { ScheduleView } from '@/features/plans/ScheduleView'
import { t } from '@/i18n'
import { useIsMobile } from '@/lib/useMediaQuery'
import { cn, daysUntil, downloadJson, formatDate, formatMinutes } from '@/lib/utils'

type View = 'map' | 'outline' | 'schedule' | 'formulas'

const MindMap = lazy(() => import('@/features/plans/MindMap').then((m) => ({ default: m.MindMap })))

const Centered = ({ children }: { children: React.ReactNode }) => <div className="flex h-full items-center justify-center text-fg-muted">{children}</div>

export function PlanPage() {
  const params = useParams()
  const planId = Number(params.planId)
  const navigate = useNavigate()
  const isMobile = useIsMobile()
  const [searchParams, setSearchParams] = useSearchParams()
  const { data: plan, isLoading } = usePlan(planId)
  const setStatus = useSetStatus(planId)
  const update = useUpdatePlan(planId)
  const del = useDeletePlan()
  const [editOpen, setEditOpen] = useState(false)
  const [reimportOpen, setReimportOpen] = useState(false)

  const view: View = params.view === 'outline' ? 'outline' : params.view === 'schedule' ? 'schedule' : params.view === 'formulas' ? 'formulas' : params.view === 'map' ? 'map' : isMobile ? 'outline' : 'map'
  const selectedId = searchParams.get('node') ? Number(searchParams.get('node')) : null

  const select = useCallback(
    (id: number | null) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if (id === null) next.delete('node')
          else next.set('node', String(id))
          return next
        },
        { replace: true },
      )
    },
    [setSearchParams],
  )

  const onSetStatus = useCallback((nodeId: number, status: Status) => setStatus.mutate({ nodeId, status }), [setStatus])

  // Escape closes the panel; m / o / s / f switch views (when not typing)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && selectedId !== null) return select(null)
      const target = e.target as HTMLElement | null
      if (e.metaKey || e.ctrlKey || e.altKey || target?.closest('input, textarea, select, [contenteditable="true"], [role="dialog"]')) return
      const views: Record<string, View> = { m: 'map', o: 'outline', s: 'schedule', f: 'formulas' }
      if (views[e.key]) navigate(`/plans/${planId}/${views[e.key]}${selectedId ? `?node=${selectedId}` : ''}`, { replace: true })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selectedId, select, navigate, planId])

  if (isLoading || !plan) {
    return (
      <div className="flex flex-1 items-center justify-center text-fg-muted">
        {isLoading ? <Spinner className="h-5 w-5" /> : t('errors.notFound')}
      </div>
    )
  }

  const days = plan.exam_date ? daysUntil(plan.exam_date) : null
  const remaining = plan.progress.minutes_total - plan.progress.minutes_done

  const onDelete = () => {
    if (confirm(t('common.confirmDelete', { name: plan.title }))) del.mutate(plan.id, { onSuccess: () => navigate(`/subjects/${plan.subject_id}`) })
  }

  // `row`: the tabs on their own line below the title (phone and tablet); four equal cells on a phone
  const tab = (v: View, icon: React.ReactNode, label: string, row = false) => (
    <Link
      to={`/plans/${plan.id}/${v}${selectedId ? `?node=${selectedId}` : ''}`}
      replace
      aria-current={view === v ? 'page' : undefined}
      className={cn(
        'inline-flex h-8 items-center justify-center gap-1.5 rounded-full px-3 text-sm font-medium transition-colors',
        row ? 'flex-1 sm:flex-none' : 'shrink-0',
        view === v ? 'bg-bg-active text-fg' : 'text-fg-muted hover:text-fg',
      )}
    >
      <span className={cn('inline-flex', row && 'max-sm:hidden')}>{icon}</span>
      {label}
    </Link>
  )

  return (
    <div className="flex h-[calc(100dvh-3.5rem-env(safe-area-inset-bottom))] flex-col md:h-dvh">
      <header className="z-20 border-b bg-bg print:hidden">
        <div className="flex min-h-16 items-center gap-2 px-3 py-2.5 md:px-5">
          <Button variant="ghost" size="icon-sm" asChild className="-ml-1 shrink-0">
            <Link to={`/subjects/${plan.subject_id}`} aria-label={t('common.back')}>
              <ArrowLeft className="h-4 w-4" />
            </Link>
          </Button>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: plan.subject_color }} />
              <h1 className="truncate text-base leading-tight font-semibold tracking-tight md:text-lg">{plan.title}</h1>
              {plan.status !== 'active' && <Badge>{t(`plan.state.${plan.status as 'paused' | 'done'}`)}</Badge>}
            </div>
            <div className="mt-0.5 flex items-center gap-2 text-xs whitespace-nowrap text-fg-muted">
              {plan.subject_name !== plan.title && (
                <>
                  <span className="truncate">{plan.subject_name}</span>
                  <span>·</span>
                </>
              )}
              <span className="shrink-0">{t('plan.progress', { done: plan.progress.nodes_done, total: plan.progress.nodes_total })}</span>
              <span className="hidden shrink-0 xl:inline">·</span>
              <span className="hidden shrink-0 xl:inline">{t('plan.remaining', { time: formatMinutes(remaining) })}</span>
              {plan.progress.ready_count > 0 && (
                <>
                  <span className="hidden shrink-0 sm:inline">·</span>
                  <span className="hidden shrink-0 font-medium text-fg sm:inline">
                    {t('plan.readyCount', { n: plan.progress.ready_count })}
                  </span>
                </>
              )}
            </div>
          </div>
          {plan.exam_date && days !== null && (
            <button onClick={() => setEditOpen(true)} className="hidden sm:block">
              <Badge color={days <= 7 && days >= 0 ? 'var(--negative)' : undefined}>
                <CalendarClock className="h-3 w-3" />
                {days >= 0 ? t('dashboard.daysLeft', { n: days }) : formatDate(plan.exam_date)}
              </Badge>
            </button>
          )}
          <div className="hidden items-center rounded-full bg-bg-sunken p-0.5 lg:flex">
            {tab('map', <Waypoints className="h-4 w-4" />, t('plan.map'))}
            {tab('outline', <ListTree className="h-4 w-4" />, t('plan.outline'))}
            {tab('schedule', <CalendarDays className="h-4 w-4" />, t('plan.schedule'))}
            {tab('formulas', <Sigma className="h-4 w-4" />, t('formulas.tab'))}
          </div>
          <Dropdown>
            <DropdownTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label={t('common.more')}>
                <MoreHorizontal className="h-4 w-4" />
              </Button>
            </DropdownTrigger>
            <DropdownContent>
              <DropdownItem onSelect={() => setEditOpen(true)}>
                <Pencil className="h-4 w-4" /> {t('plan.edit')}
              </DropdownItem>
              <DropdownItem onSelect={() => setReimportOpen(true)}>
                <Upload className="h-4 w-4" /> {t('plan.reimport')}
              </DropdownItem>
              <DropdownSeparator />
              {plan.status === 'active' ? (
                <>
                  <DropdownItem onSelect={() => update.mutate({ status: 'paused', clear_exam: false })}>
                    <Pause className="h-4 w-4" /> {t('plan.pause')}
                  </DropdownItem>
                  <DropdownItem onSelect={() => update.mutate({ status: 'done', clear_exam: false })}>
                    <CircleCheck className="h-4 w-4" /> {t('plan.finish')}
                  </DropdownItem>
                </>
              ) : (
                <DropdownItem onSelect={() => update.mutate({ status: 'active', clear_exam: false })}>
                  <Play className="h-4 w-4" /> {plan.status === 'paused' ? t('plan.resume') : t('plan.reopen')}
                </DropdownItem>
              )}
              <DropdownSeparator />
              <DropdownLabel>{t('plan.export')}</DropdownLabel>
              <DropdownItem onSelect={() => downloadJson(exportUrl(plan.id, true), `${plan.key}.json`)}>
                <Download className="h-4 w-4" /> {t('plan.exportWithProgress')}
              </DropdownItem>
              <DropdownItem onSelect={() => downloadJson(exportUrl(plan.id, false), `${plan.key}.json`)}>
                <Download className="h-4 w-4" /> {t('plan.exportClean')}
              </DropdownItem>
              <DropdownSeparator />
              <DropdownItem danger onSelect={onDelete}>
                <Trash2 className="h-4 w-4" /> {t('plan.delete')}
              </DropdownItem>
            </DropdownContent>
          </Dropdown>
        </div>
        <ProgressBar value={plan.progress.percent} color={plan.subject_color} height="h-[3px]" className="rounded-none" />
        <nav className="flex items-center gap-1 border-t px-3 py-1 lg:hidden">
          {tab('map', <Waypoints className="h-4 w-4" />, t('plan.map'), true)}
          {tab('outline', <ListTree className="h-4 w-4" />, t('plan.outline'), true)}
          {tab('schedule', <CalendarDays className="h-4 w-4" />, t('plan.schedule'), true)}
          {tab('formulas', <Sigma className="h-4 w-4" />, t('formulas.tab'), true)}
        </nav>
      </header>

      <div className={cn('relative min-h-0 flex-1', view !== 'map' && 'scrollbar-thin overflow-y-auto', view !== 'map' && selectedId !== null && 'md:pr-[440px]')}>
        {view === 'map' ? (
          <Suspense fallback={<Centered><Spinner className="h-5 w-5" /></Centered>}>
            <MindMap plan={plan} selectedId={selectedId} onSelect={select} onSetStatus={onSetStatus} />
          </Suspense>
        ) : view === 'schedule' ? (
          <ScheduleView plan={plan} selectedId={selectedId} onSelect={select} onSetStatus={onSetStatus} onEditPlan={() => setEditOpen(true)} />
        ) : view === 'formulas' ? (
          <FormulaSheet plan={plan} onSelect={select} />
        ) : (
          <OutlineView plan={plan} selectedId={selectedId} onSelect={select} onSetStatus={onSetStatus} />
        )}
      </div>

      <NodePanel plan={plan} nodeId={selectedId} onClose={() => select(null)} onSelect={select} onSetStatus={onSetStatus} />
      <PlanEditDialog open={editOpen} onOpenChange={setEditOpen} plan={plan} />
      <ImportDialog open={reimportOpen} onOpenChange={setReimportOpen} subjectId={plan.subject_id} planId={plan.id} planTitle={plan.title} />
    </div>
  )
}
