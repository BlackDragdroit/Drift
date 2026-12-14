// Weak spots and exercises to retry: what went wrong lately in Drift's own practice.
import { Target } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { useDashboardV2 } from '@/api/learning'
import { ExerciseDialog } from '@/features/exercises/ExerciseDialog'
import { RESULT_COLOR } from '@/features/exercises/ExerciseRow'
import { t } from '@/i18n'

export function WeakSpots() {
  const { data } = useDashboardV2()
  const [exerciseId, setExerciseId] = useState<number | null>(null)
  if (!data || (data.weak_spots.length === 0 && data.retry_exercises.length === 0)) return null
  return (
    <section className="mt-8">
      <h2 className="mb-2.5 flex items-center gap-2 text-sm font-semibold tracking-tight">
        {t('dashboard2.weakSpots')}
        <span className="text-xs font-normal text-fg-subtle">· {t('dashboard2.weakHint')}</span>
      </h2>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <ul className="min-w-0 space-y-2">
          {data.weak_spots.map((w) => (
            <li key={w.node_id}>
              <Link to={`/plans/${w.plan_id}?node=${w.node_id}`} className="card flex items-center gap-3 p-3 transition-colors hover:border-line-strong">
                <Target className="h-4 w-4 shrink-0 text-negative" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{w.title}</span>
                  <span className="block truncate text-xs text-fg-muted">{w.plan_title.startsWith(w.subject_name) ? w.plan_title : `${w.subject_name} · ${w.plan_title}`}</span>
                </span>
                <span className="flex shrink-0 flex-col items-end text-xs">
                  <span className="font-semibold text-negative">{Math.round(w.score * 100)}%</span>
                  <span className="text-fg-subtle">{t('dashboard2.weakCount', { failed: w.failed, n: w.attempts })}</span>
                </span>
              </Link>
            </li>
          ))}
          {data.weak_spots.length === 0 && <li className="rounded-xl border border-dashed px-4 py-5 text-sm text-fg-muted">{t('dashboard2.noWeak')}</li>}
        </ul>
        {data.retry_exercises.length > 0 && (
          <div>
            <p className="mb-1.5 label">{t('dashboard2.retry')}</p>
            <ul className="card divide-y">
              {data.retry_exercises.map((e) => (
                <li key={e.id}>
                  <button onClick={() => setExerciseId(e.id)} className="flex w-full items-center gap-3 px-3 py-2 text-left text-sm hover:bg-bg-sunken">
                    <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: RESULT_COLOR[e.last_result] }} />
                    <span className="min-w-0 flex-1 truncate">
                      {e.number && <span className="mr-1.5 text-xs text-fg-subtle">{e.number}</span>}
                      {e.title}
                    </span>
                    <span className="shrink-0 text-xs text-fg-subtle">{e.subject_name}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      <ExerciseDialog exerciseId={exerciseId} onClose={() => setExerciseId(null)} />
    </section>
  )
}
