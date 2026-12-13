import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router'

import { useStudyEvents, useStudyStatus } from '@/api/study'
import { t } from '@/i18n'
import { EventRow } from './EventRow'

/** The next exams and deadlines from JKU, for the dashboard and a subject page. Hidden when nothing is synced. */
export function StudyDeadlines({ subjectId, days = 14, limit = 5 }: { subjectId?: number; days?: number; limit?: number }) {
  const { data: status } = useStudyStatus()
  const { data: events } = useStudyEvents({ days, subject_id: subjectId }, !!status?.connected)
  if (!status?.connected || !events?.length) return null
  return (
    <section>
      <h2 className="mb-2.5 flex items-center gap-2 text-sm font-semibold tracking-tight">
        <span className="flex-1">{t('study.deadlinesCard')}</span>
        <Link to="/study" className="flex items-center gap-1 text-xs font-normal text-fg-muted hover:text-fg">
          {t('study.allDates')} <ArrowRight className="h-3 w-3" />
        </Link>
      </h2>
      <ul className="card divide-y">
        {events.slice(0, limit).map((e) => (
          <EventRow key={e.id} event={e} compact />
        ))}
      </ul>
    </section>
  )
}
