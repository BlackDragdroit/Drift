import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, ExternalLink, FileText, GraduationCap, Plus, RefreshCw } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'

import { useSubjects } from '@/api/hooks'
import {
  invalidateAfterSync,
  useCourseFiles,
  useCourses,
  useGrades,
  useImportFile,
  useLinkCourse,
  useStudyEvents,
  useStudyStatus,
  useSubjectsFromCourses,
  useSyncNow,
  type Course,
  type GradesOverview,
} from '@/api/study'
import { PageHeader } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/input'
import { Badge, Checkbox, EmptyState, Spinner } from '@/components/ui/misc'
import { EventRow } from '@/features/study/EventRow'
import { ExamRegistrations } from '@/features/study/ExamRegistrations'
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
            <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
              <ComingUp />
              <GradesCard />
            </div>
            <ExamRegistrations />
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

// ----------------------------------------------------------------------------- grades

function GradesCard() {
  const { data } = useGrades()
  const [all, setAll] = useState(false)
  if (!data) return null
  return (
    <section className="min-w-0">
      <h2 className="mb-2.5 text-sm font-semibold tracking-tight">{t('study.grades')}</h2>
      {data.grades.length === 0 ? (
        <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('study.noGrades')}</p>
      ) : (
        <div className="card p-4">
          <div className="grid grid-cols-2 gap-3">
            <Figure label={t('study.ectsPassed')} value={fmt(data.ects_passed, 1)} />
            <Figure label={t('study.average')} value={data.average != null ? fmt(data.average, 2) : '–'} hint={t('study.averageHint')} />
          </div>
          <ul className="mt-4 space-y-1.5 border-t pt-3">
            {data.semesters.map((s) => (
              <li key={s.code} className="flex items-baseline gap-2 text-sm">
                <span className="flex-1 truncate">{s.name}</span>
                <span className="text-xs text-fg-muted tabular-nums">{t('study.ects', { n: fmt(s.ects, 1) })}</span>
                <span className="w-9 text-right font-medium tabular-nums">{s.average != null ? fmt(s.average, 1) : '–'}</span>
              </li>
            ))}
          </ul>
          <button onClick={() => setAll((v) => !v)} className="mt-3 text-xs font-medium text-fg-muted hover:text-fg">
            {t('study.allGrades', { n: data.grades.length })}
          </button>
          {all && <GradeList grades={data.grades} />}
        </div>
      )}
    </section>
  )
}

function GradeList({ grades }: { grades: GradesOverview['grades'] }) {
  return (
    <ul className="well mt-2 divide-y rounded-lg">
      {grades.map((g) => (
        <li key={g.id} className="px-3 py-2">
          <div className="flex items-baseline gap-2">
            <span className="min-w-0 flex-1 truncate text-sm">{g.title}</span>
            <span className={cn('shrink-0 text-sm font-medium', !g.passed && 'text-negative')}>{g.value != null ? fmt(g.value, 0) : g.passed ? '✓' : '–'}</span>
          </div>
          <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-fg-muted">
            <span>{g.grade}</span>
            {g.ects != null && <span className="tabular-nums">· {t('study.ects', { n: fmt(g.ects, 1) })}</span>}
            {g.graded_on && <span className="tabular-nums">· {new Date(g.graded_on).toLocaleDateString()}</span>}
            {g.preliminary && <Badge>{t('study.preliminary')}</Badge>}
          </p>
        </li>
      ))}
    </ul>
  )
}

function Figure({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <p className="label">{label}</p>
      <p className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      {hint && <p className="text-[11px] text-fg-subtle">{hint}</p>}
    </div>
  )
}

// ----------------------------------------------------------------------------- courses

function CoursesSection({ courses }: { courses?: Course[] }) {
  const create = useSubjectsFromCourses()
  const unlinked = (courses ?? []).filter((c) => !c.subject_id).length
  return (
    <section>
      <div className="mb-1 flex items-center gap-2">
        <h2 className="flex-1 text-sm font-semibold tracking-tight">{t('study.courses')}</h2>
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

function CourseFiles({ course }: { course: Course }) {
  const { data: files } = useCourseFiles(course.id, true)
  const add = useImportFile()
  const [error, setError] = useState<{ id: number; message: string } | null>(null)
  if (!files) return <Spinner />
  const sections = [...new Set(files.map((f) => f.section))]
  return (
    <div className="well w-full rounded-lg p-3">
      {!course.subject_id && <p className="mb-2 text-xs text-fg-muted">{t('study.filesLinkFirst')}</p>}
      {sections.map((section) => (
        <div key={section} className="mb-2 last:mb-0">
          {section && <p className="mb-1 label">{section}</p>}
          <ul className="space-y-0.5">
            {files
              .filter((f) => f.section === section)
              .map((f) => (
                <li key={f.id} className="flex items-center gap-2 text-sm">
                  <a href={f.url} target="_blank" rel="noreferrer" className="flex min-w-0 flex-1 items-center gap-1.5 truncate hover:underline">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
                    <span className="truncate">{f.name}</span>
                  </a>
                  {f.document_id ? (
                    <span className="flex shrink-0 items-center gap-1 text-xs text-positive">
                      <Check className="h-3 w-3" />
                      {t('study.inDocuments')}
                    </span>
                  ) : f.outcome === 'not_pdf' ? (
                    <span className="shrink-0 text-xs text-fg-subtle">{t('study.notPdf')}</span>
                  ) : (
                    course.subject_id && (
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={add.isPending}
                        onClick={() => {
                          setError(null)
                          add.mutate(f.id, { onError: (e) => setError({ id: f.id, message: e.message }) })
                        }}
                      >
                        {add.isPending && add.variables === f.id ? <Spinner /> : <Plus className="h-3.5 w-3.5" />}
                        <span className="hidden sm:inline">{t('study.addToDocuments')}</span>
                      </Button>
                    )
                  )}
                </li>
              ))}
          </ul>
        </div>
      ))}
      {error && <p className="mt-2 text-xs text-negative">{error.message}</p>}
    </div>
  )
}

function ExternalChip({ href, label }: { href: string; label: string }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs text-fg-muted transition-colors hover:border-line-strong hover:text-fg">
      {label}
      <ExternalLink className="h-3 w-3" />
    </a>
  )
}

// ----------------------------------------------------------------------------- helpers

function fmt(n: number, digits: number) {
  return n.toLocaleString(undefined, { minimumFractionDigits: digits ? Math.min(1, digits) : 0, maximumFractionDigits: digits })
}
