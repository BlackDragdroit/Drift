import { ArrowLeft, CalendarClock, ClipboardList, Dumbbell, FileText, MoreHorizontal, Pencil, Sparkles, Trash2, Upload } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { useDeleteSubject, useExercises, useSubject } from '@/api/hooks'
import { type Course, useCourses, useStudyStatus } from '@/api/study'
import { PageHeader } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Badge, Dropdown, DropdownContent, DropdownItem, DropdownSeparator, DropdownTrigger, EmptyState, ProgressBar, Spinner } from '@/components/ui/misc'
import { DocumentsSection } from '@/features/documents/DocumentsSection'
import { ExerciseDialog } from '@/features/exercises/ExerciseDialog'
import { ExerciseRow } from '@/features/exercises/ExerciseRow'
import { LearnHarnessSection } from '@/features/learnharness/LearnHarness'
import { CourseFiles, ExternalChip } from '@/features/study/CourseFiles'
import { ExamRegistrations } from '@/features/study/ExamRegistrations'
import { StudyDeadlines } from '@/features/study/StudyDeadlines'
import { GenerationPromptDialog } from '@/features/plans/GenerationPromptDialog'
import { ImportDialog } from '@/features/plans/ImportDialog'
import { SubjectDialog } from '@/features/subjects/SubjectDialog'
import { SubjectIcon } from '@/features/subjects/SubjectIcon'
import { t } from '@/i18n'
import { cn, daysUntil, formatDate, formatMinutes } from '@/lib/utils'

const TABS = ['overview', 'learn', 'material', 'practice'] as const
type Tab = (typeof TABS)[number]

/** A subject is the course as you learn it: its JKU courses, exams and dates, plans, material and exercises. */
export function SubjectPage() {
  const subjectId = Number(useParams().subjectId)
  const { data: subject, isLoading } = useSubject(subjectId)
  const { data: exercises } = useExercises({ subject_id: subjectId })
  const del = useDeleteSubject()
  const navigate = useNavigate()
  const [editOpen, setEditOpen] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [promptOpen, setPromptOpen] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const [exerciseId, setExerciseId] = useState<number | null>(searchParams.get('exercise') ? Number(searchParams.get('exercise')) : null)
  const { data: status } = useStudyStatus()
  const { data: courses } = useCourses(subjectId, !!status?.connected)
  const asked = searchParams.get('tab') as Tab | null
  const tab: Tab = asked && TABS.includes(asked) ? asked : searchParams.has('exercise') ? 'practice' : status && (!status.connected || courses?.length === 0) ? 'learn' : 'overview'
  const setTab = (id: Tab) =>
    setSearchParams(
      (p) => {
        p.set('tab', id)
        return p
      },
      { replace: true },
    )

  if (isLoading || !subject) {
    return (
      <div className="flex flex-1 items-center justify-center text-fg-muted">
        {isLoading ? <Spinner className="h-5 w-5" /> : t('errors.notFound')}
      </div>
    )
  }

  const onDelete = () => {
    if (confirm(`${t('common.confirmDelete', { name: subject.name })}\n${t('subject.deleteWarning')}`)) {
      del.mutate(subject.id, { onSuccess: () => navigate('/subjects') })
    }
  }

  return (
    <>
      <PageHeader
        back={
          <Button variant="ghost" size="icon-sm" asChild className="-ml-2 md:hidden">
            <Link to="/subjects" aria-label={t('common.back')}>
              <ArrowLeft className="h-4 w-4" />
            </Link>
          </Button>
        }
        title={
          <span className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md" style={{ background: `color-mix(in oklab, ${subject.color} 18%, transparent)`, color: subject.color }}>
              <SubjectIcon name={subject.icon} className="h-4 w-4" />
            </span>
            {subject.name}
          </span>
        }
        subtitle={subject.description || undefined}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => setPromptOpen(true)}>
              <Sparkles className="h-4 w-4" /> <span className="hidden sm:inline">{t('import.generationPrompt')}</span>
            </Button>
            <Button variant="outline" size="sm" onClick={() => setImportOpen(true)}>
              <Upload className="h-4 w-4" /> <span className="hidden sm:inline">{t('dashboard.importPlan')}</span>
            </Button>
            <Dropdown>
              <DropdownTrigger asChild>
                <Button variant="ghost" size="icon-sm" aria-label={t('common.more')}>
                  <MoreHorizontal className="h-4 w-4" />
                </Button>
              </DropdownTrigger>
              <DropdownContent>
                <DropdownItem onSelect={() => setEditOpen(true)}>
                  <Pencil className="h-4 w-4" /> {t('common.edit')}
                </DropdownItem>
                <DropdownSeparator />
                <DropdownItem danger onSelect={onDelete}>
                  <Trash2 className="h-4 w-4" /> {t('common.delete')}
                </DropdownItem>
              </DropdownContent>
            </Dropdown>
          </>
        }
      />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6">
        <div role="tablist" aria-label={subject.name} className="mb-6 inline-flex max-w-full overflow-x-auto rounded-full bg-bg-sunken p-1">
          {TABS.map((id) => (
            <button
              key={id}
              role="tab"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
              className={cn('h-8 shrink-0 rounded-full px-3.5 text-sm transition-colors', tab === id ? 'bg-bg-active font-medium text-fg' : 'text-fg-muted hover:text-fg')}
            >
              {t(`course.tabs.${id}`)}
            </button>
          ))}
        </div>

        {tab === 'overview' && (
          <div className="space-y-8">
            <SubjectCourses courses={courses} />
            <ExamRegistrations subjectId={subject.id} />
            <StudyDeadlines subjectId={subject.id} days={60} />
          </div>
        )}

        {tab === 'learn' && (
          <div className="space-y-8">
            <section>
              <h2 className="mb-2.5 text-sm font-semibold tracking-tight">{t('subject.plans')}</h2>
              {subject.plans.length === 0 ? (
                <EmptyState
                  icon={<FileText className="h-8 w-8" />}
                  title={t('subject.noPlans')}
                  hint={t('subject.noPlansHint')}
                  action={
                    <div className="flex gap-2">
                      <Button variant="outline" onClick={() => setPromptOpen(true)}>
                        <Sparkles className="h-4 w-4" /> {t('import.generationPrompt')}
                      </Button>
                      <Button variant="primary" onClick={() => setImportOpen(true)}>
                        <Upload className="h-4 w-4" /> {t('dashboard.importPlan')}
                      </Button>
                    </div>
                  }
                />
              ) : (
                <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {[...subject.plans].sort(byStatus).map((p) => {
                    const days = p.exam_date && p.status === 'active' ? daysUntil(p.exam_date) : null
                    return (
                      <li key={p.id}>
                        <Link to={`/plans/${p.id}`} className={cn('block card p-4 transition-colors hover:border-line-strong', p.status !== 'active' && 'opacity-60 hover:opacity-100')}>
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <p className="truncate font-medium">{p.title}</p>
                              <p className="mt-0.5 text-xs text-fg-muted">
                                {t('subject.nodes', { n: p.progress.nodes_total })} · {t('plan.readyCount', { n: p.progress.ready_count })} ·{' '}
                                {t('plan.remaining', { time: formatMinutes(p.progress.minutes_total - p.progress.minutes_done) })}
                              </p>
                            </div>
                            {p.status !== 'active' && <Badge>{t(`plan.state.${p.status as 'paused' | 'done'}`)}</Badge>}
                            {p.exam_date && days !== null && (
                              <Badge color={days <= 7 && days >= 0 ? 'var(--negative)' : undefined}>
                                <CalendarClock className="h-3 w-3" />
                                {days >= 0 ? t('dashboard.daysLeft', { n: days }) : formatDate(p.exam_date)}
                              </Badge>
                            )}
                          </div>
                          <div className="mt-3 flex items-center gap-2">
                            <ProgressBar value={p.progress.percent} color={subject.color} className="flex-1" />
                            <span className="text-xs font-medium tabular-nums">{Math.round(p.progress.percent)}%</span>
                          </div>
                        </Link>
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>

            <LearnHarnessSection subjectId={subject.id} />
          </div>
        )}

        {tab === 'material' && (
          <div className="space-y-8">
            {courses?.some((c) => c.file_count > 0) && (
              <section>
                <h2 className="mb-2.5 text-sm font-semibold tracking-tight">{t('course.moodleFiles')}</h2>
                <div className="space-y-3">
                  {courses
                    .filter((c) => c.file_count > 0)
                    .map((c) => (
                      <div key={c.id}>
                        {courses.length > 1 && <p className="mb-1 text-xs text-fg-muted">{c.title} · <span className="font-mono">{c.lva_number}</span></p>}
                        <CourseFiles course={c} />
                      </div>
                    ))}
                </div>
              </section>
            )}
            <DocumentsSection subjectId={subject.id} plans={subject.plans} courses={courses} />
          </div>
        )}

        {tab === 'practice' && (
          <div className="space-y-8">
            <section>
              <div className="mb-2.5 flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold tracking-tight">
                  {t('subject.exercises')}
                  {exercises && exercises.length > 0 && <span className="rounded-full bg-bg-sunken px-1.5 py-0.5 text-[11px] text-fg-muted tabular-nums">{exercises.length}</span>}
                </h2>
                {exercises && exercises.length > 0 && (
                  <Button size="sm" variant="outline" asChild>
                    <Link to={`/practice?subject=${subject.id}`}>
                      <Dumbbell className="h-4 w-4" /> {t('practice.title')}
                    </Link>
                  </Button>
                )}
              </div>
              {exercises && exercises.length > 0 ? (
                <ul className="card divide-y">
                  {exercises.map((e) => (
                    <ExerciseRow key={e.id} exercise={e} onOpen={() => setExerciseId(e.id)} />
                  ))}
                </ul>
              ) : (
                <p className="flex items-center gap-2 rounded-xl border border-dashed px-4 py-5 text-sm text-fg-muted">
                  <ClipboardList className="h-4 w-4" /> {t('node.noExercises')}
                </p>
              )}
            </section>
          </div>
        )}
      </main>

      <SubjectDialog open={editOpen} onOpenChange={setEditOpen} subject={subject} />
      <ImportDialog open={importOpen} onOpenChange={setImportOpen} subjectId={subject.id} />
      <GenerationPromptDialog open={promptOpen} onOpenChange={setPromptOpen} defaultTopic={subject.name} />
      <ExerciseDialog
        exerciseId={exerciseId}
        onClose={() => {
          setExerciseId(null)
          if (searchParams.has('exercise'))
            setSearchParams(
              (p) => {
                p.delete('exercise')
                return p
              },
              { replace: true },
            )
        }}
      />
    </>
  )
}

/** Active plans first; paused and finished ones keep their order after them. */
function byStatus(a: { status: string }, b: { status: string }) {
  return Number(a.status !== 'active') - Number(b.status !== 'active')
}

/** The JKU courses behind a subject, with their links; or a hint to link one. */
function SubjectCourses({ courses }: { courses?: Course[] }) {
  if (!courses) return null
  if (courses.length === 0) return <p className="rounded-xl border border-dashed px-4 py-5 text-sm text-fg-muted">{t('course.noCourse')}</p>
  return (
    <section>
      <h2 className="mb-2.5 text-sm font-semibold tracking-tight">{t('course.courses')}</h2>
      <ul className="card divide-y">
        {courses.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium">
                {c.title} <span className="font-normal text-fg-muted">{c.kind}</span>
              </span>
              <span className="block text-xs text-fg-muted tabular-nums">
                <span className="font-mono">{c.lva_number}</span>
                {c.ects != null && ` · ${t('study.ects', { n: c.ects })}`}
                {c.semester_code && ` · ${c.semester_code}`}
              </span>
            </span>
            <span className="flex gap-1.5">
              {c.url && <ExternalChip href={c.url} label={t('study.kusss')} />}
              {c.moodle_url && <ExternalChip href={c.moodle_url} label={t('study.moodle')} />}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
