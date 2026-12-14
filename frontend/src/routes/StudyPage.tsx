import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CalendarClock, FileText, GraduationCap, Plus, RefreshCw } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'

import { useSubjects } from '@/api/hooks'
import {
  invalidateAfterSync,
  useCourses,
  useExamOffers,
  useLinkCourse,
  useStudyEvents,
  useStudyStatus,
  useSubjectsFromCourses,
  useSyncNow,
  type Course,
  type ExamOffer,
} from '@/api/study'
import { PageHeader } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { Checkbox, EmptyState, ProgressBar, Spinner } from '@/components/ui/misc'
import { CourseFiles, ExternalChip } from '@/features/study/CourseFiles'
import { EventRow } from '@/features/study/EventRow'
import { dayLabel, groupByDay, relative } from '@/features/study/time'
import { t } from '@/i18n'
import { cn, parseUtc } from '@/lib/utils'

const HORIZON_DAYS = 60

export function StudyPage() {
  const { data: status } = useStudyStatus()
  const connected = !!status?.connected
  const sync = useSyncNow()
  const qc = useQueryClient()
  const wasRunning = useRef(false)

  // When a sync finishes, everything it may have written is refreshed.
  useEffect(() => {
    if (wasRunning.current && status && !status.running) invalidateAfterSync(qc)
    wasRunning.current = !!status?.running
  }, [status, qc])

  const { data: courses } = useCourses(undefined, connected)
  const semester = courses?.find((c) => c.semester_code)?.semester_code
  const running = !!status?.running || sync.isPending

  return (
    <>
      <PageHeader
        title={t('study.title')}
        subtitle={
          connected
            ? status?.last_ok_at
              ? t('study.subtitle', { semester: semester ?? '', when: relative(parseUtc(status.last_ok_at)) }).replace(/^ · /, '')
              : t('study.neverSynced')
            : undefined
        }
        actions={
          connected && (
            <Button variant="outline" size="sm" onClick={() => sync.mutate()} disabled={running}>
              {running ? <Spinner /> : <RefreshCw className="h-4 w-4" />}
              <span className="hidden sm:inline">{running ? t('study.syncing') : t('study.syncNow')}</span>
            </Button>
          )
        }
      />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6">
        {!status && (
          <div className="flex justify-center py-20 text-fg-muted">
            <Spinner className="h-5 w-5" />
          </div>
        )}
        {status && !connected && (
          <EmptyState
            icon={<GraduationCap className="h-8 w-8" />}
            title={t('study.notConnected')}
            hint={status.available ? t('study.notConnectedHint') : t('study.off')}
            action={
              status.available && (
                <Button variant="primary" asChild>
                  <Link to="/settings">{t('study.openSettings')}</Link>
                </Button>
              )
            }
          />
        )}
        {status && connected && (
          <div className="space-y-8">
            {status.problems.length > 0 && (
              <div className="well flex gap-3 rounded-lg p-3 text-sm">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
                <div className="min-w-0">
                  <p className="font-medium">{t('study.problems')}</p>
                  <ul className="mt-1 space-y-0.5 text-fg-muted">
                    {status.problems.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
            <CourseCards courses={courses} />
            <ComingUp />
            <CoursesSection courses={courses} />
          </div>
        )}
      </main>
    </>
  )
}

// ----------------------------------------------------------------------------- coming up

function ComingUp() {
  const [lectures, setLectures] = useState(false)
  const { data: events } = useStudyEvents({ days: lectures ? 14 : HORIZON_DAYS, include_lectures: lectures })
  const groups = useMemo(() => groupByDay(events ?? []), [events])
  return (
    <section className="min-w-0">
      <div className="mb-2.5 flex items-center gap-2">
        <h2 className="flex-1 text-sm font-semibold tracking-tight">{t('study.comingUp')}</h2>
        <Checkbox checked={lectures} onCheckedChange={setLectures} label={<span className="text-xs text-fg-muted">{t('study.showLectures')}</span>} />
      </div>
      {!events && <Spinner />}
      {events && events.length === 0 && (
        <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('study.nothingComingUp', { n: HORIZON_DAYS })}</p>
      )}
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
    </section>
  )
}

// ----------------------------------------------------------------------------- course cards

/** One card per subject that has courses this semester: its LVAs, next date, exam and progress. */
function CourseCards({ courses }: { courses?: Course[] }) {
  const { data: subjects } = useSubjects()
  const { data: offers } = useExamOffers()
  const cards = useMemo(() => {
    const bySubject = new Map<number, Course[]>()
    for (const c of courses ?? []) if (c.subject_id) bySubject.set(c.subject_id, [...(bySubject.get(c.subject_id) ?? []), c])
    return [...bySubject.entries()].map(([id, cs]) => ({ subject: subjects?.find((s) => s.id === id), courses: cs })).filter((x) => x.subject)
  }, [courses, subjects])
  const linked = new Set(cards.map((c) => c.subject!.id))
  const others = (subjects ?? []).filter((s) => !s.archived && !linked.has(s.id))
  if (!courses || cards.length === 0) return null
  return (
    <section>
      <h2 className="mb-2.5 text-sm font-semibold tracking-tight">{t('semester.subjects')}</h2>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map(({ subject, courses: cs }) => {
          const s = subject!
          const ects = cs.reduce((n, c) => n + (c.ects ?? 0), 0)
          const next = cs.map((c) => c.next_event).filter((e) => !!e).sort((a, b) => a!.starts_at.localeCompare(b!.starts_at))[0]
          const mine = (offers ?? []).filter((o) => o.subject_id === s.id)
          const exam = mine.find((o) => o.state === 'registered') ?? mine.find((o) => o.state === 'open' || o.state === 'full') ?? mine.find((o) => o.state === 'upcoming')
          return (
            <li key={s.id}>
              <Link to={`/subjects/${s.id}`} className="card flex h-full flex-col p-4 transition-colors hover:border-line-strong">
                <p className="flex items-center gap-2 font-medium">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: s.color }} aria-hidden />
                  <span className="truncate">{s.name}</span>
                </p>
                <p className="mt-0.5 text-xs text-fg-muted">
                  {cs.map((c) => (
                    <span key={c.id} className="mr-2 inline-block">
                      <span className="font-mono">{c.lva_number}</span> {c.kind}
                    </span>
                  ))}
                  {ects > 0 && <span className="tabular-nums">{t('study.ects', { n: fmt(ects, 1) })}</span>}
                </p>
                <div className="mt-3 space-y-1 text-xs">
                  {next && (
                    <p className="truncate text-fg-muted">
                      {t('study.next', { when: `${dayLabel(next.starts_at)} ${parseUtc(next.starts_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}` })}
                    </p>
                  )}
                  {exam && <ExamLine offer={exam} />}
                </div>
                <div className="mt-auto flex items-center gap-2 pt-3">
                  <ProgressBar value={s.progress?.percent ?? 0} color={s.color} className="flex-1" />
                  <span className="text-xs font-medium text-fg-muted tabular-nums">{Math.round(s.progress?.percent ?? 0)}%</span>
                </div>
              </Link>
            </li>
          )
        })}
      </ul>
      {others.length > 0 && (
        <p className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
          <span>{t('semester.otherSubjects')}</span>
          {others.map((s) => (
            <Link key={s.id} to={`/subjects/${s.id}`} className="inline-flex items-center gap-1.5 hover:text-fg">
              <span className="h-1.5 w-1.5 rounded-full" style={{ background: s.color }} aria-hidden />
              {s.name}
            </Link>
          ))}
        </p>
      )}
    </section>
  )
}

function ExamLine({ offer: o }: { offer: ExamOffer }) {
  const day = parseUtc(o.starts_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  const at = (v: string | null) => (v ? parseUtc(v).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) : '–')
  const text =
    o.state === 'registered'
      ? t('semester.examRegistered', { day })
      : o.state === 'upcoming'
        ? t('semester.examOpens', { day, when: at(o.window_start) })
        : t('semester.examOpen', { day, when: at(o.window_end) })
  return (
    <p className={cn('flex items-center gap-1 truncate', o.state === 'registered' ? 'text-positive' : o.state === 'upcoming' ? 'text-fg-muted' : 'text-warning')}>
      <CalendarClock className="h-3 w-3 shrink-0" />
      <span className="truncate">{text}</span>
    </p>
  )
}

// ----------------------------------------------------------------------------- courses

function CoursesSection({ courses }: { courses?: Course[] }) {
  const create = useSubjectsFromCourses()
  const unlinked = (courses ?? []).filter((c) => !c.subject_id).length
  return (
    <section>
      <div className="mb-1 flex items-center gap-2">
        <h2 className="flex-1 text-sm font-semibold tracking-tight">{t('semester.allCourses')}</h2>
        {unlinked > 1 && (
          <Button variant="outline" size="sm" disabled={create.isPending} title={t('study.createSubjectsHint')} onClick={() => create.mutate(undefined)}>
            <Plus className="h-3.5 w-3.5" />
            {t('study.createSubjects', { n: unlinked })}
          </Button>
        )}
      </div>
      <p className="mb-2.5 text-xs text-fg-muted">{t('study.linkHint')}</p>
      {!courses && <Spinner />}
      {courses && courses.length === 0 && <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('study.noCourses')}</p>}
      {courses && courses.length > 0 && (
        <ul className="card divide-y">
          {courses.map((c) => (
            <CourseRow key={c.id} course={c} />
          ))}
        </ul>
      )}
    </section>
  )
}

function CourseRow({ course: c }: { course: Course }) {
  const { data: subjects } = useSubjects()
  const link = useLinkCourse()
  const create = useSubjectsFromCourses()
  const subject = subjects?.find((s) => s.id === c.subject_id)
  const [open, setOpen] = useState(false)
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2.5">
      <div className="min-w-48 flex-1">
        <p className="flex items-center gap-2 text-sm font-medium">
          <span className="truncate">{c.title}</span>
          <span className="shrink-0 text-xs font-normal text-fg-subtle">{c.kind}</span>
        </p>
        <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-fg-muted">
          <span className="font-mono">{c.lva_number}</span>
          {c.ects != null && <span className="tabular-nums">· {t('study.ects', { n: fmt(c.ects, 1) })}</span>}
          {c.next_event && <span>· {t('study.next', { when: `${dayLabel(c.next_event.starts_at)} ${parseUtc(c.next_event.starts_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}` })}</span>}
        </p>
      </div>
      <div className="flex w-full flex-wrap items-center gap-1.5 sm:ml-auto sm:w-auto">
        {subject && <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: subject.color }} aria-hidden />}
        <Select
          aria-label={t('study.subject')}
          className="min-w-0 flex-1 text-sm sm:w-52 sm:flex-none"
          value={c.subject_id ?? ''}
          disabled={link.isPending}
          onChange={(e) => link.mutate({ id: c.id, subjectId: e.target.value ? Number(e.target.value) : null })}
        >
          <option value="">{t('study.noSubject')}</option>
          {subjects?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
        {!c.subject_id && (
          <Button variant="ghost" size="sm" disabled={create.isPending} onClick={() => create.mutate([c.id])}>
            <Plus className="h-3.5 w-3.5" />
            {t('study.createSubject')}
          </Button>
        )}
        {c.url && <ExternalChip href={c.url} label={t('study.kusss')} />}
        {c.moodle_url && <ExternalChip href={c.moodle_url} label={t('study.moodle')} />}
        {c.file_count > 0 && (
          <button
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            className={cn('inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs text-fg-muted transition-colors hover:border-line-strong hover:text-fg', open && 'bg-bg-active text-fg')}
          >
            <FileText className="h-3 w-3" />
            {t('study.files', { n: c.file_count })}
          </button>
        )}
      </div>
      {open && <CourseFiles course={c} />}
    </li>
  )
}

// ----------------------------------------------------------------------------- helpers

function fmt(n: number, digits: number) {
  return n.toLocaleString(undefined, { minimumFractionDigits: digits ? Math.min(1, digits) : 0, maximumFractionDigits: digits })
}
