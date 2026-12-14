import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { useSubjects } from '@/api/hooks'
import { type StudyEvent, useStudyEvents, useStudyStatus } from '@/api/study'
import { PageHeader } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { Checkbox, EmptyState, Spinner } from '@/components/ui/misc'
import { EventRow } from '@/features/study/EventRow'
import { localDay } from '@/features/study/time'
import { t } from '@/i18n'
import { cn, parseUtc } from '@/lib/utils'

function addDays(d: Date, n: number) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
}

/** Monday on or before the 1st, six weeks: the grid always has the same height. */
function gridOf(month: Date) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1)
  const start = addDays(first, -((first.getDay() + 6) % 7))
  return Array.from({ length: 42 }, (_, i) => addDays(start, i))
}

function monthParam(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

/** Month view of every JKU date: lectures, exams, deadlines; filter by subject. */
export function CalendarPage() {
  const { data: status } = useStudyStatus()
  const { data: subjects } = useSubjects()
  const [params, setParams] = useSearchParams()
  const [today] = useState(() => localDay(new Date().toISOString()))
  const month = useMemo(() => {
    const m = /^(\d{4})-(\d{2})$/.exec(params.get('m') ?? '')
    return m ? new Date(Number(m[1]), Number(m[2]) - 1, 1) : new Date(today.getFullYear(), today.getMonth(), 1)
  }, [params, today])
  const subjectId = Number(params.get('subject')) || undefined
  const [lectures, setLectures] = useState(true)
  const [picked, setPicked] = useState<Date | null>(null)
  const days = useMemo(() => gridOf(month), [month])
  const { data: events, isLoading } = useStudyEvents(
    { start: days[0].toISOString(), end: addDays(days[41], 1).toISOString(), include_lectures: lectures, include_done: true, subject_id: subjectId },
    !!status?.connected,
  )
  const byDay = useMemo(() => {
    const out = new Map<string, StudyEvent[]>()
    for (const e of events ?? []) {
      const key = localDay(e.starts_at).toDateString()
      out.set(key, [...(out.get(key) ?? []), e])
    }
    return out
  }, [events])
  const color = (e: StudyEvent) => subjects?.find((s) => s.id === e.subject_id)?.color ?? 'var(--fg-subtle)'
  const inMonth = (d: Date) => d.getMonth() === month.getMonth()
  const selected = picked && days.some((d) => d.getTime() === picked.getTime()) ? picked : inMonth(today) ? today : new Date(month)
  const dayEvents = byDay.get(selected.toDateString()) ?? []

  const go = (delta: number) => {
    const next = delta === 0 ? new Date(today.getFullYear(), today.getMonth(), 1) : new Date(month.getFullYear(), month.getMonth() + delta, 1)
    setPicked(delta === 0 ? today : null)
    setParams(
      (p) => {
        p.set('m', monthParam(next))
        return p
      },
      { replace: true },
    )
  }
  const setSubject = (id: string) =>
    setParams(
      (p) => {
        if (id) p.set('subject', id)
        else p.delete('subject')
        return p
      },
      { replace: true },
    )

  const title = month.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
  const weekdays = days.slice(0, 7).map((d) => d.toLocaleDateString(undefined, { weekday: 'short' }))

  return (
    <>
      <PageHeader
        title={t('calendar.title')}
        subtitle={title}
        actions={
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon-sm" onClick={() => go(-1)} aria-label={t('calendar.previous')}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Button variant="outline" size="sm" onClick={() => go(0)}>
              {t('study.today')}
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={() => go(1)} aria-label={t('calendar.next')}>
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        }
      />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6">
        {status && !status.connected ? (
          <EmptyState
            title={t('calendar.notConnected')}
            hint={t('calendar.notConnectedHint')}
            action={
              <Button variant="outline" asChild>
                <Link to="/settings">{t('nav.settings')}</Link>
              </Button>
            }
          />
        ) : (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-2">
              <Select value={subjectId ?? ''} onChange={(e) => setSubject(e.target.value)} className="w-auto min-w-44" aria-label={t('calendar.subject')}>
                <option value="">{t('calendar.allSubjects')}</option>
                {(subjects ?? [])
                  .filter((s) => !s.archived)
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
              </Select>
              <Checkbox checked={lectures} onCheckedChange={setLectures} label={<span className="text-xs text-fg-muted">{t('study.showLectures')}</span>} />
              {isLoading && <Spinner />}
            </div>
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_300px]">
              <div className="card overflow-hidden">
                <div className="grid grid-cols-7 border-b">
                  {weekdays.map((w) => (
                    <p key={w} className="px-2 py-2 text-center text-xs text-fg-muted md:text-left">
                      {w}
                    </p>
                  ))}
                </div>
                <div className="grid grid-cols-7">
                  {days.map((d, i) => {
                    const list = byDay.get(d.toDateString()) ?? []
                    const isToday = d.getTime() === today.getTime()
                    const isSelected = d.getTime() === selected.getTime()
                    return (
                      <button
                        key={d.getTime()}
                        onClick={() => setPicked(d)}
                        aria-pressed={isSelected}
                        aria-label={`${d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}, ${t('calendar.count', { n: list.length })}`}
                        className={cn(
                          'flex min-h-14 min-w-0 flex-col items-center gap-1 p-1 text-left transition-colors hover:bg-bg-sunken md:min-h-28 md:items-stretch md:p-1.5',
                          i % 7 !== 6 && 'border-r',
                          i < 35 && 'border-b',
                          isSelected && 'bg-bg-sunken',
                        )}
                      >
                        <span
                          className={cn(
                            'flex h-6 min-w-6 items-center justify-center self-center rounded-full px-1 text-xs tabular-nums md:self-start',
                            !inMonth(d) && 'text-fg-subtle',
                            isToday && 'bg-fg font-medium text-bg',
                          )}
                        >
                          {d.getDate()}
                        </span>
                        {/* phone: dots */}
                        <span className="flex flex-wrap justify-center gap-0.5 md:hidden">
                          {list.slice(0, 4).map((e) => (
                            <span key={e.id} className={cn('h-1.5 w-1.5 rounded-full', e.done && 'opacity-40')} style={{ background: color(e) }} />
                          ))}
                        </span>
                        {/* wider: chips */}
                        <span className="hidden min-w-0 flex-col gap-0.5 md:flex">
                          {list.slice(0, 3).map((e) => (
                            <Chip key={e.id} event={e} color={color(e)} />
                          ))}
                          {list.length > 3 && <span className="px-1 text-[11px] text-fg-muted">{t('calendar.more', { n: list.length - 3 })}</span>}
                        </span>
                      </button>
                    )
                  })}
                </div>
              </div>
              <section>
                <h2 className="mb-2.5 text-sm font-semibold tracking-tight">
                  {selected.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}
                </h2>
                {dayEvents.length === 0 ? (
                  <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('calendar.free')}</p>
                ) : (
                  <ul className="card divide-y">
                    {dayEvents.map((e) => (
                      <EventRow key={e.id} event={e} />
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </>
        )}
      </main>
    </>
  )
}

function Chip({ event: e, color }: { event: StudyEvent; color: string }) {
  const start = parseUtc(e.starts_at)
  const time = start.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  const allDay = time === '00:00'
  return (
    <span
      className={cn(
        'flex min-w-0 items-center gap-1 rounded-md px-1 py-0.5 text-[11px] leading-tight',
        e.kind === 'exam' ? 'font-medium text-fg' : 'text-fg-muted',
        e.done && 'line-through opacity-60',
      )}
      style={e.kind === 'exam' ? { background: `color-mix(in oklab, ${color} 16%, transparent)` } : undefined}
      title={e.title}
    >
      <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: color }} aria-hidden />
      {!allDay && <span className="hidden shrink-0 tabular-nums xl:inline">{time}</span>}
      <span className="truncate">{e.kind === 'lecture' ? (e.course_title ?? e.title) : e.title}</span>
    </span>
  )
}
