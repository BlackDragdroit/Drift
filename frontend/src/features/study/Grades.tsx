// Grades from KUSSS: ECTS passed, the weighted average, per semester, and the full list.
import { useState } from 'react'

import { type GradesOverview, useGrades } from '@/api/study'
import { Badge } from '@/components/ui/misc'
import { t } from '@/i18n'
import { cn } from '@/lib/utils'

export function GradesCard() {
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


function fmt(n: number, digits: number) {
  return n.toLocaleString(undefined, { minimumFractionDigits: digits ? Math.min(1, digits) : 0, maximumFractionDigits: digits })
}
