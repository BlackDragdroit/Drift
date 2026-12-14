import { Check, ExternalLink, GraduationCap, MessageCircleQuestion, MoreHorizontal, Network, Trash2, Upload } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import {
  fetchLhPlan,
  openPendingTab,
  useCreateLhSession,
  useForgetLhSession,
  useLhSessions,
  useLhStatus,
  useMarkLhImported,
  type LhSession,
} from '@/api/hub'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Field, Textarea } from '@/components/ui/input'
import { Dropdown, DropdownContent, DropdownItem, DropdownTrigger, Spinner } from '@/components/ui/misc'
import { ImportDialog } from '@/features/plans/ImportDialog'
import { t } from '@/i18n'
import { parseUtc } from '@/lib/utils'

type Kind = 'plan' | 'learn' | 'practice'

/** Goal prompt → create the LearnHarness session → open it in a new tab. */
export function StartDialog({ open, onOpenChange, kind, subjectId, nodeId }: { open: boolean; onOpenChange: (o: boolean) => void; kind: Kind; subjectId?: number; nodeId?: number }) {
  const create = useCreateLhSession()
  const [goal, setGoal] = useState('')

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const tab = openPendingTab()
    create.mutate(
      { kind, subject_id: subjectId ?? null, node_id: nodeId ?? null, goal },
      {
        onSuccess: (s) => {
          tab.go(s.url)
          setGoal('')
          onOpenChange(false)
        },
        onError: () => tab.close(),
      },
    )
  }

  const title = kind === 'plan' ? t('lh.plan') : kind === 'practice' ? t('lh.practice') : t('lh.learn')
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={title} description={kind === 'plan' ? t('lh.planHint') : undefined}>
        <form onSubmit={submit} className="space-y-4">
          <Field label={t('lh.goal')}>
            <Textarea rows={3} autoFocus value={goal} onChange={(e) => setGoal(e.target.value)} placeholder={kind === 'plan' ? t('lh.goalPlaceholder') : t('lh.learnGoalPlaceholder')} />
          </Field>
          {create.error && <p className="text-sm text-negative">{create.error.message}</p>}
          <Button type="submit" variant="primary" className="w-full" disabled={create.isPending}>
            {create.isPending ? <Spinner /> : <ExternalLink className="h-4 w-4" />} {t('lh.start')}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function stateLabel(s: LhSession): { text: string; tone: string } {
  if (!s.reachable) return { text: t('lh.state.unreachable'), tone: 'text-negative' }
  if (s.imported_plan_id) return { text: t('lh.imported'), tone: 'text-positive' }
  if (s.node_count > 0) return { text: t('lh.state.planReady', { n: s.node_count }), tone: 'text-positive' }
  if (s.waiting_for_you) return { text: t('lh.state.waiting'), tone: 'text-warning' }
  if (s.busy) return { text: t('lh.state.working'), tone: 'text-fg-muted' }
  return { text: t('lh.state.inProgress'), tone: 'text-fg-muted' }
}

/** Subject page: start a planning session and bring finished maps back as plans. */
export function LearnHarnessSection({ subjectId }: { subjectId: number }) {
  const { data: status } = useLhStatus()
  const { data: sessions } = useLhSessions({ subject_id: subjectId }, !!status?.enabled)
  const forget = useForgetLhSession()
  const markImported = useMarkLhImported()
  const [startOpen, setStartOpen] = useState(false)
  const [importing, setImporting] = useState<{ session: LhSession; content: string } | null>(null)
  const [loadingPlan, setLoadingPlan] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (!status?.enabled) return null
  const planSessions = sessions?.filter((s) => s.kind === 'plan') ?? []

  const openImport = async (s: LhSession) => {
    setLoadingPlan(s.id)
    setError(null)
    try {
      setImporting({ session: s, content: await fetchLhPlan(s.id) })
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setLoadingPlan(null)
    }
  }

  return (
    <section>
      <div className="mb-2.5 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold tracking-tight">{t('lh.title')}</h2>
        <Button size="sm" variant="outline" onClick={() => setStartOpen(true)}>
          <Network className="h-4 w-4" /> {t('lh.plan')}
        </Button>
      </div>
      {planSessions.length === 0 ? (
        <p className="rounded-xl border border-dashed px-4 py-5 text-sm text-fg-muted">{t('lh.planHint')}</p>
      ) : (
        <ul className="card divide-y">
          {planSessions.map((s) => {
            const st = stateLabel(s)
            return (
              <li key={s.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                {s.waiting_for_you ? <MessageCircleQuestion className="h-4 w-4 text-fg-muted" /> : <Network className="h-4 w-4 text-fg-muted" />}
                <div className="min-w-48 flex-1">
                  <p className="truncate text-sm font-medium">{s.title}</p>
                  <p className="text-xs tabular-nums text-fg-muted">
                    <span className={st.tone}>{st.text}</span> · {parseUtc(s.created_at).toLocaleDateString()}
                  </p>
                </div>
                <div className="ml-auto flex items-center gap-2">
                  {s.imported_plan_id ? (
                    <Button size="sm" variant="ghost" asChild>
                      <Link to={`/plans/${s.imported_plan_id}`}>
                        <Check className="h-4 w-4" /> {t('lh.imported')}
                      </Link>
                    </Button>
                  ) : (
                    s.node_count > 0 && (
                      <Button size="sm" variant="outline" disabled={loadingPlan === s.id} onClick={() => openImport(s)}>
                        {loadingPlan === s.id ? <Spinner /> : <Upload className="h-4 w-4" />} {t('lh.importPlan')}
                      </Button>
                    )
                  )}
                  <Button size="sm" variant="outline" asChild>
                    <a href={s.url} target="_blank" rel="noopener">
                      <ExternalLink className="h-4 w-4" /> {t('lh.open')}
                    </a>
                  </Button>
                  <Dropdown>
                    <DropdownTrigger asChild>
                      <Button variant="ghost" size="icon-sm" aria-label={t('common.more')}>
                        <MoreHorizontal className="h-4 w-4" />
                      </Button>
                    </DropdownTrigger>
                    <DropdownContent>
                      <DropdownItem danger onSelect={() => forget.mutate(s.id)}>
                        <Trash2 className="h-4 w-4" /> {t('lh.forget')}
                      </DropdownItem>
                    </DropdownContent>
                  </Dropdown>
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {error && <p className="mt-2 text-sm text-negative">{error}</p>}
      <StartDialog open={startOpen} onOpenChange={setStartOpen} kind="plan" subjectId={subjectId} />
      <ImportDialog
        open={importing !== null}
        onOpenChange={(o) => !o && setImporting(null)}
        subjectId={subjectId}
        initialContent={importing?.content}
        onImported={(planId) => importing && markImported.mutate({ sessionId: importing.session.id, planId })}
      />
    </section>
  )
}

/** Topic panel: open a teaching or practice session for this topic. */
export function LearnWithLearnHarness({ nodeId }: { nodeId: number }) {
  const { data: status } = useLhStatus()
  const [kind, setKind] = useState<Kind | null>(null)
  if (!status?.enabled) return null
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      <Button size="sm" variant="outline" onClick={() => setKind('learn')}>
        <GraduationCap className="h-4 w-4" /> {t('lh.learn')}
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setKind('practice')}>
        {t('lh.practice')}
      </Button>
      <StartDialog open={kind !== null} onOpenChange={(o) => !o && setKind(null)} kind={kind ?? 'learn'} nodeId={nodeId} />
    </div>
  )
}
