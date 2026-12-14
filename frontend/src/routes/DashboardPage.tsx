import { AlarmClock, AlertTriangle, ArrowRight, CalendarClock, Flame, GraduationCap, Layers, Plus, Sparkles, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useOutletContext } from 'react-router'

import { useLhStatus } from '@/api/hub'
import { type DashboardNode, useDashboardV2 } from '@/api/learning'
import { type ExamOffer, useExamOffers, useStudyEvents, useStudyStatus } from '@/api/study'
import type { Status } from '@/api/types'
import { PageHeader } from '@/components/layout/AppShell'
import { StatusDot } from '@/components/StatusControl'
import { Button } from '@/components/ui/button'
import { Badge, EmptyState, ProgressBar, Spinner } from '@/components/ui/misc'
import { StartDialog } from '@/features/learnharness/LearnHarness'
import { EventRow } from '@/features/study/EventRow'
import { dayLabel, groupByDay, localDay } from '@/features/study/time'
import { t } from '@/i18n'
import { cn, formatDate, formatMinutes, parseUtc } from '@/lib/utils'

/** Today: what is on (lectures, deadlines, exams), what needs doing, and what to learn next. */
export function DashboardPage() {
  const { data, isLoading } = useDashboardV2()
  const { data: status } = useStudyStatus()
  const connected = !!status?.connected
  const { openImport } = useOutletContext<{ openImport: () => void }>()
  const [today] = useState(() => new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' }))
  const empty = data && data.subjects_count === 0 && status && !connected

  return (
    <>
      <PageHeader title={t('dashboard.title')} subtitle={today} />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6">
        {isLoading && (
          <div className="flex justify-center py-20 text-fg-muted">
            <Spinner className="h-5 w-5" />
          </div>
        )}
        {empty && (
          <EmptyState
            icon={<Sparkles className="h-8 w-8" />}
            title={t('dashboard.empty')}
            hint={t('today.emptyHint')}
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="outline" asChild>
                  <Link to="/subjects"><Plus className="h-4 w-4" /> {t('dashboard.newSubject')}</Link>
                </Button>
                <Button variant="outline" onClick={openImport}>
                  <Upload className="h-4 w-4" /> {t('dashboard.importPlan')}
                </Button>
                {status?.available && (
                  <Button variant="primary" asChild>
                    <Link to="/settings"><GraduationCap className="h-4 w-4" /> {t('today.connectJku')}</Link>
                  </Button>
                )}
              </div>
            }
          />
        )}
        {data && !empty && (
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
            <div className="min-w-0 space-y-8">
              <NextUp data={data} />
              {connected && <Agenda />}
              {connected && <ToDo />}
            </div>
            <aside className="space-y-5">
              <StreakCard streak={data.streak} />
              {(data.flashcards_due > 0 || data.flashcards_new > 0) && (
                <Link to="/review" className="card flex items-center gap-3 p-4 transition-colors hover:border-line-strong">
                  <Layers className="h-5 w-5 text-fg-muted" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium">{t('cards.reviewAll')}</span>
                    <span className="block text-xs text-fg-muted">{t('cards.due', { n: data.flashcards_due })} · {t('cards.new', { n: data.flashcards_new })}</span>
                  </span>
                  <ArrowRight className="h-4 w-4 text-fg-subtle" />
                </Link>
              )}
              {data.exams.length > 0 && (
              <Section title={t('dashboard.upcomingExams')}>
                <div className="space-y-2">
                  {data.exams.map((e) => (
                    <Link key={e.plan_id} to={`/plans/${e.plan_id}/schedule`} className="card block p-3.5 transition-colors hover:border-line-strong">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium">{e.plan_title}</p>
                          <p className="truncate text-xs text-fg-muted">
                            {e.exam_name ? `${e.exam_name} · ` : ''}
                            {formatDate(e.exam_date)}
                          </p>
                        </div>
                        <Badge color={e.days_left <= 7 ? 'var(--negative)' : undefined}>
                          <CalendarClock className="h-3 w-3" />
                          {e.days_left === 0 ? t('dashboard.examToday') : t('dashboard.daysLeft', { n: e.days_left })}
                        </Badge>
                      </div>
                      <div className="mt-3 flex items-center gap-2">
                        <ProgressBar value={e.percent} color={e.subject_color} className="flex-1" />
                        <span className="text-xs font-medium text-fg-muted">{Math.round(e.percent)}%</span>
                      </div>
                      <p className={cn('mt-1.5 flex items-center gap-1 text-xs', e.behind ? 'text-negative' : 'text-fg-subtle')}>
                        {e.behind && <AlertTriangle className="h-3 w-3" />}
                        {t('plan.remaining', { time: formatMinutes(e.minutes_remaining) })} · {t('dashboard2.needPerDay', { time: formatMinutes(e.needed_per_day) })}
                        {e.behind && ` · ${t('dashboard2.behind')}`}
                      </p>
                    </Link>
                  ))}
                </div>
              </Section>
              )}
              <div className="card p-4 text-sm">
                <p className="text-xs font-medium text-fg-subtle">Overall</p>
                <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">
                  {data.nodes_done}
                  <span className="text-base font-normal text-fg-muted"> / {data.nodes_total}</span>
                </p>
                <ProgressBar value={data.nodes_total ? (100 * data.nodes_done) / data.nodes_total : 0} className="mt-2" />
                <p className="mt-2 text-xs text-fg-muted">
                  {data.plans_count} {data.plans_count === 1 ? 'plan' : 'plans'} · {data.subjects_count} {data.subjects_count === 1 ? 'subject' : 'subjects'} · {data.exercises_total} {t('subject.exercises').toLowerCase()}
                </p>
              </div>
            </aside>
          </div>
        )}
      </main>
    </>
  )
}

// ----------------------------------------------------------------------------- learn next

type Pick = { node: DashboardNode; reason: 'due' | 'progress' | 'ready' }

/** One topic per subject: due today first, then what is in progress, then what is unblocked. */
function NextUp({ data }: { data: NonNullable<ReturnType<typeof useDashboardV2>['data']> }) {
  const { data: lh } = useLhStatus()
  const [learn, setLearn] = useState<DashboardNode | null>(null)
  const picks = useMemo(() => {
    const bySubject = new Map<number, Pick>()
    const add = (nodes: DashboardNode[], reason: Pick['reason']) => nodes.forEach((n) => bySubject.has(n.subject_id) || bySubject.set(n.subject_id, { node: n, reason }))
    add(data.due_today, 'due')
    add(data.in_progress, 'progress')
    add(data.ready, 'ready')
    const examDay = new Map(data.exams.map((e) => [e.plan_id, e.days_left]))
    return [...bySubject.values()].sort((a, b) => (examDay.get(a.node.plan_id) ?? 999) - (examDay.get(b.node.plan_id) ?? 999)).slice(0, 4)
  }, [data])
  const examFor = (planId: number) => data.exams.find((e) => e.plan_id === planId)
  return (
    <Section title={t('today.nextUp')} hint={lh?.enabled ? t('today.nextUpHint') : undefined}>
      {picks.length === 0 ? (
        <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('today.nothingToLearn')}</p>
      ) : (
        <ul className={cn('grid grid-cols-1 gap-3', picks.length > 1 && 'sm:grid-cols-2')}>
          {picks.map(({ node: n, reason }, i) => {
            const exam = examFor(n.plan_id)
            return (
              <li key={n.node_id} className="card flex min-w-0 flex-col p-4">
                <p className="flex items-center gap-1.5 text-xs text-fg-muted">
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: n.subject_color }} aria-hidden />
                  <span className="min-w-0 flex-1 truncate">{n.subject_name}</span>
                  {exam && (
                    <Badge color={exam.days_left <= 7 ? 'var(--negative)' : undefined}>
                      <CalendarClock className="h-3 w-3" />
                      {exam.days_left === 0 ? t('dashboard.examToday') : t('dashboard.daysLeft', { n: exam.days_left })}
                    </Badge>
                  )}
                </p>
                <Link to={`/plans/${n.plan_id}?node=${n.node_id}`} className="mt-2 flex items-start gap-2 hover:underline">
                  <StatusDot status={n.status as Status} />
                  <span className="min-w-0 text-sm leading-snug font-medium">{n.title}</span>
                </Link>
                <p className="mt-1 text-xs text-fg-muted">
                  {t(`today.reason.${reason}`)}
                  {n.estimated_minutes > 0 && ` · ${formatMinutes(n.estimated_minutes)}`}
                </p>
                <div className="mt-auto flex items-center gap-2 pt-3">
                  {lh?.enabled ? (
                    <Button size="sm" variant={i === 0 ? 'primary' : 'outline'} onClick={() => setLearn(n)}>
                      <GraduationCap className="h-4 w-4" /> {t('lh.learn')}
                    </Button>
                  ) : (
                    <Button size="sm" variant={i === 0 ? 'primary' : 'outline'} asChild>
                      <Link to={`/plans/${n.plan_id}?node=${n.node_id}`}>{t('today.open')}</Link>
                    </Button>
                  )}
                  {lh?.enabled && (
                    <Button size="sm" variant="ghost" asChild>
                      <Link to={`/plans/${n.plan_id}?node=${n.node_id}`}>{t('today.open')}</Link>
                    </Button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      <StartDialog open={learn !== null} onOpenChange={(o) => !o && setLearn(null)} kind="learn" nodeId={learn?.node_id} subjectId={learn?.subject_id} />
    </Section>
  )
}

// ----------------------------------------------------------------------------- today and tomorrow

function Agenda() {
  const { data: events } = useStudyEvents({ days: 2, include_lectures: true })
  const [keep] = useState(() => {
    const now = new Date()
    return new Set([0, 1].map((d) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + d).toDateString()))
  })
  const groups = useMemo(() => groupByDay((events ?? []).filter((e) => keep.has(localDay(e.starts_at).toDateString()))), [events, keep])
  return (
    <Section title={t('today.agenda')}>
      {!events && <Spinner />}
      {events && groups.length === 0 && <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('today.nothingScheduled')}</p>}
      <div className="space-y-5">
        {groups.map(([day, items]) => (
          <div key={day}>
            <p className="mb-1.5 label">{dayLabel(items[0].starts_at)}</p>
            <ul className="card divide-y">
              {items.map((e) => (
                <EventRow key={e.id} event={e} />
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Section>
  )
}

// ----------------------------------------------------------------------------- to do

/** Open exam registrations, armed auto-registrations and deadlines of the next week. */
function ToDo() {
  const { data: offers } = useExamOffers()
  const { data: events } = useStudyEvents({ days: 7 })
  const regs = (offers ?? []).filter((o) => o.state === 'open' || o.state === 'full' || (o.auto && o.auto_status === 'planned'))
  const deadlines = (events ?? []).filter((e) => e.kind === 'deadline' && !e.done)
  if (regs.length === 0 && deadlines.length === 0) return null
  return (
    <Section title={t('today.todo')}>
      <ul className="card divide-y">
        {regs.map((o) => (
          <RegistrationRow key={o.id} offer={o} />
        ))}
        {deadlines.map((e) => (
          <EventRow key={e.id} event={e} />
        ))}
      </ul>
    </Section>
  )
}

function RegistrationRow({ offer: o }: { offer: ExamOffer }) {
  const armed = o.auto && o.auto_status === 'planned'
  const until = o.window_end ? parseUtc(o.window_end).toLocaleString(undefined, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '–'
  const opens = o.window_start ? parseUtc(o.window_start).toLocaleString(undefined, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '–'
  return (
    <li>
      <Link to="/exams" className="flex items-center gap-3 px-3 py-2.5 transition-colors hover:bg-bg-sunken">
        {armed ? <AlarmClock className="h-4 w-4 shrink-0 text-info" /> : <GraduationCap className="h-4 w-4 shrink-0 text-fg-muted" />}
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{t('today.register', { title: o.title })}</span>
          {o.note && <span className="block truncate text-xs text-fg">{o.note}</span>}
          <span className={cn('block truncate text-xs', armed ? 'text-info' : 'text-fg-muted')}>
            {formatDate(o.starts_at.slice(0, 10))} · {armed ? t('exams.state.armed', { when: opens }) : t('exams.state.open', { when: until })}
          </span>
        </span>
        <ArrowRight className="h-4 w-4 shrink-0 text-fg-subtle" />
      </Link>
    </li>
  )
}

// ----------------------------------------------------------------------------- bits

function StreakCard({ streak }: { streak: { current: number; longest: number; active_today: boolean; minutes_today: number; days: string[] } }) {
  const last7 = Array.from({ length: 7 }, (_, i) => {
    const d = new Date()
    d.setDate(d.getDate() - (6 - i))
    return d.toISOString().slice(0, 10)
  })
  const active = new Set(streak.days)
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <p className="text-xs font-medium text-fg-subtle">{t('dashboard2.streak')}</p>
        <span className="text-xs text-fg-subtle">{t('dashboard2.bestStreak', { n: streak.longest })}</span>
      </div>
      <div className="mt-1 flex items-end gap-3">
        <p className="flex items-center gap-1.5 text-2xl font-semibold tracking-tight tabular-nums">
          <Flame className={cn('h-6 w-6', streak.current > 0 ? 'text-status-progress' : 'text-fg-subtle')} />
          {streak.current === 1 ? t('dashboard2.day') : t('dashboard2.days', { n: streak.current })}
        </p>
        <p className="pb-1 text-xs text-fg-muted">{formatMinutes(streak.minutes_today)} {t('dashboard2.minutesToday')}</p>
      </div>
      <div className="mt-3 flex gap-1">
        {last7.map((d) => (
          <span key={d} className={cn('h-2 flex-1 rounded-full', active.has(d) ? 'bg-fg' : 'bg-bg-raised')} title={d} />
        ))}
      </div>
    </div>
  )
}

function Section({ title, count, empty, hint, children }: { title: string; count?: number; empty?: string; hint?: string; children: React.ReactNode }) {
  const isEmpty = count === 0
  return (
    <section>
      <h2 className="mb-2.5 flex items-center gap-2 text-sm font-semibold tracking-tight">
        {title}
        {count !== undefined && count > 0 && <span className="rounded-full bg-bg-sunken px-1.5 py-0.5 text-[11px] font-medium text-fg-muted tabular-nums">{count}</span>}
        {hint && <span className="text-xs font-normal text-fg-subtle">· {hint}</span>}
      </h2>
      {isEmpty && empty ? <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{empty}</p> : children}
    </section>
  )
}

