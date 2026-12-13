import { BookOpen, CalendarDays, Check, ClipboardCheck, ExternalLink, GraduationCap } from 'lucide-react'
import { useState } from 'react'

import { useSubjects } from '@/api/hooks'
import { useMarkEventDone, type StudyEvent } from '@/api/study'
import { Badge, Tooltip } from '@/components/ui/misc'
import { t } from '@/i18n'
import { cn, parseUtc } from '@/lib/utils'

import { dayLabel, relative } from './time'

const KIND_ICON: Record<string, React.ReactNode> = {
  exam: <GraduationCap className="h-4 w-4" />,
  deadline: <ClipboardCheck className="h-4 w-4" />,
  lecture: <BookOpen className="h-4 w-4" />,
  other: <CalendarDays className="h-4 w-4" />,
}

export function EventRow({ event: e, compact = false }: { event: StudyEvent; compact?: boolean }) {
  const done = useMarkEventDone()
  const { data: subjects } = useSubjects()
  const subject = subjects?.find((s) => s.id === e.subject_id)
  const start = parseUtc(e.starts_at)
  const [now] = useState(() => Date.now())
  const hours = (start.getTime() - now) / 3_600_000
  const urgent = e.kind === 'deadline' && hours < 72
  const time = start.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  const allDay = time === '00:00' && e.kind === 'exam'
  return (
    <li className="flex items-start gap-3 px-3 py-2.5">
      <span className={cn('mt-0.5 shrink-0 text-fg-muted', e.kind === 'exam' && 'text-fg', urgent && 'text-warning')}>{KIND_ICON[e.kind] ?? KIND_ICON.other}</span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{e.title}</p>
        <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-fg-muted">
          {subject && <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: subject.color }} aria-hidden />}
          <span className="tabular-nums">
            {compact && `${dayLabel(e.starts_at)} · `}
            {!allDay && time}
            {e.ends_at && !allDay && `–${parseUtc(e.ends_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`}
          </span>
          {e.location && <span>· {e.location}</span>}
          {!compact && e.course_title && e.course_title !== e.title && <span className="truncate">· {e.course_title}</span>}
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        {e.kind === 'exam' &&
          (e.status === 'registered' ? (
            <Badge color="var(--positive)">
              <Check className="h-3 w-3" />
              {t('study.registered')}
            </Badge>
          ) : (
            !compact && <Badge>{t('study.notRegistered')}</Badge>
          ))}
        {urgent && !compact && <Badge color="var(--warning)">{relative(start)}</Badge>}
        {e.url && (
          <Tooltip content={t('study.open')}>
            <a href={e.url} target="_blank" rel="noreferrer" className="rounded-full p-1.5 text-fg-subtle transition-colors hover:bg-bg-sunken hover:text-fg" aria-label={t('study.open')}>
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </Tooltip>
        )}
        {e.kind === 'deadline' && (
          <Tooltip content={e.done ? t('study.markOpen') : t('study.markDone')}>
            <button
              onClick={() => done.mutate({ id: e.id, done: !e.done })}
              className="rounded-full p-1.5 text-fg-subtle transition-colors hover:bg-bg-sunken hover:text-fg"
              aria-label={t('study.markDone')}
            >
              <Check className="h-3.5 w-3.5" />
            </button>
          </Tooltip>
        )}
      </div>
    </li>
  )
}

