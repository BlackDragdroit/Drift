import { Play, RefreshCw } from 'lucide-react'

import { useRunTask, useTasks } from '@/api/hub'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'
import { cn, parseUtc } from '@/lib/utils'

import { Card, Row } from './parts'

const tone: Record<string, string> = { ok: 'text-positive', error: 'text-negative', skipped: 'text-fg-muted', running: 'text-fg-muted' }

export function TasksCard() {
  const { data: tasks } = useTasks()
  const run = useRunTask()
  if (!tasks?.length) return null
  return (
    <Card title={t('settings.tasks')}>
      <div className="space-y-3">
        {tasks.map((task) => {
          const last = task.last_run
          const running = task.running || last?.status === 'running'
          const status = running ? 'running' : last?.status
          return (
            <Row
              key={task.name}
              icon={<RefreshCw className="h-4 w-4" />}
              title={`${task.name} · ${t('settings.taskEvery', { n: Math.round(task.interval_hours) })}`}
              hint={task.description}
              meta={
                <p className={cn('mt-1 text-xs tabular-nums', status && tone[status])} title={last?.message || undefined}>
                  {last
                    ? `${t(`settings.runStatus.${status}` as 'settings.runStatus.ok')} · ${parseUtc(last.started_at).toLocaleString()}`
                    : t('settings.taskNever')}
                </p>
              }
            >
              <Button variant="outline" size="sm" disabled={running || run.isPending} onClick={() => run.mutate(task.name)}>
                {running ? <Spinner /> : <Play className="h-4 w-4" />} {t('settings.taskRun')}
              </Button>
            </Row>
          )
        })}
      </div>
    </Card>
  )
}
