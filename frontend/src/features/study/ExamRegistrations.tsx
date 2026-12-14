// Exam registration (Phase 4a): the exam dates of your courses, register on a click (after a
// dialog that names exactly what is sent) or let Drift register the moment KUSSS opens it.
import { AlarmClock, Check, X } from 'lucide-react'
import { useMemo, useState } from 'react'

import { type ExamOffer, useExamAuto, useExamOffers, useRegisterExam } from '@/api/study'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Checkbox, Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'
import { cn, parseUtc } from '@/lib/utils'

/** All exam dates of your courses, or (with `subjectId`) those of one subject's courses. */
export function ExamRegistrations({ subjectId }: { subjectId?: number }) {
  const { data: all } = useExamOffers()
  const offers = useMemo(() => (subjectId ? all?.filter((o) => o.subject_id === subjectId) : all), [all, subjectId])
  const [showClosed, setShowClosed] = useState(false)
  const [dialog, setDialog] = useState<{ offer: ExamOffer; mode: 'register' | 'auto' } | null>(null)
  const visible = useMemo(() => (offers ?? []).filter((o) => showClosed || o.state !== 'closed'), [offers, showClosed])
  const closed = (offers ?? []).length - (offers ?? []).filter((o) => o.state !== 'closed').length
  if (subjectId && !offers?.length) return null
  return (
    <section>
      <div className="mb-1 flex items-center gap-2">
        <h2 className="flex-1 text-sm font-semibold tracking-tight">{t('exams.title')}</h2>
        {closed > 0 && (
          <Checkbox checked={showClosed} onCheckedChange={setShowClosed} label={<span className="text-xs text-fg-muted">{t('exams.showClosed', { n: closed })}</span>} />
        )}
      </div>
      {subjectId ? <div className="mb-2.5" /> : <p className="mb-2.5 text-xs text-fg-muted">{t('exams.hint')}</p>}
      {!offers && <Spinner />}
      {offers && visible.length === 0 && <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-fg-muted">{t('exams.none')}</p>}
      {visible.length > 0 && (
        <ul className="card divide-y">
          {visible.map((o) => (
            <OfferRow key={o.id} offer={o} onRegister={() => setDialog({ offer: o, mode: 'register' })} onAuto={() => setDialog({ offer: o, mode: 'auto' })} />
          ))}
        </ul>
      )}
      <Dialog open={dialog != null} onOpenChange={(v) => !v && setDialog(null)}>
        {dialog && <ConfirmDialog offer={offers?.find((o) => o.id === dialog.offer.id) ?? dialog.offer} mode={dialog.mode} onDone={() => setDialog(null)} />}
      </Dialog>
    </section>
  )
}

function OfferRow({ offer: o, onRegister, onAuto }: { offer: ExamOffer; onRegister: () => void; onAuto: () => void }) {
  const auto = useExamAuto()
  const armed = o.auto && o.auto_status === 'planned'
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2.5">
      <div className="min-w-48 flex-1">
        <p className="flex items-center gap-2 text-sm font-medium">
          <span className="truncate">{o.title}</span>
          <span className="shrink-0 font-mono text-xs font-normal text-fg-subtle">{o.lva_number}</span>
        </p>
        {o.note && <p className="text-[13px] font-medium text-fg">{o.note}</p>}
        <p className="text-xs text-fg-muted tabular-nums">
          {when(o)}
          {o.location && ` · ${o.location}`}
        </p>
        <StateLine offer={o} armed={armed} />
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        {(o.state === 'open' || o.state === 'full') && (
          <Button variant="outline" size="sm" onClick={onRegister}>
            {t('exams.register')}
          </Button>
        )}
        {o.state === 'upcoming' &&
          (armed ? (
            <Button variant="ghost" size="sm" disabled={auto.isPending} onClick={() => auto.mutate({ offer: o, on: false })}>
              {t('exams.autoOff')}
            </Button>
          ) : (
            <Button variant="outline" size="sm" onClick={onAuto}>
              <AlarmClock className="h-3.5 w-3.5" />
              {t('exams.autoOn')}
            </Button>
          ))}
      </div>
    </li>
  )
}

function StateLine({ offer: o, armed }: { offer: ExamOffer; armed: boolean }) {
  const places = o.capacity != null ? t('exams.places', { n: o.registered_count ?? 0, max: o.capacity }) : o.registered_count != null ? t('exams.registeredCount', { n: o.registered_count }) : ''
  let main: React.ReactNode
  if (o.state === 'registered')
    main = (
      <span className="inline-flex items-center gap-1 text-positive">
        <Check className="h-3 w-3" />
        {t('exams.state.registered')}
        {o.signoff_until && <span className="text-fg-muted">· {t('exams.signoffUntil', { when: stamp(o.signoff_until) })}</span>}
      </span>
    )
  else if (o.state === 'open') main = <span>{t('exams.state.open', { when: o.window_end ? stamp(o.window_end) : '–' })}</span>
  else if (o.state === 'full') main = <span className="text-warning">{t('exams.state.full')}</span>
  else if (o.state === 'upcoming')
    main = armed ? (
      <span className="inline-flex items-center gap-1 text-info">
        <AlarmClock className="h-3 w-3" />
        {t('exams.state.armed', { when: o.window_start ? stamp(o.window_start) : '–' })}
      </span>
    ) : (
      <span>{t('exams.state.upcoming', { when: o.window_start ? stamp(o.window_start) : '–' })}</span>
    )
  else main = <span>{t('exams.state.closed')}</span>
  return (
    <>
      <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-fg-muted">
        {main}
        {places && o.state !== 'registered' && <span className="tabular-nums">· {places}</span>}
      </p>
      {o.last_ok === false && o.last_message && <p className="mt-0.5 text-xs text-negative">{o.last_message}</p>}
      {o.auto && o.auto_status === 'failed' && !o.last_message && <p className="mt-0.5 text-xs text-negative">{t('exams.autoFailed')}</p>}
    </>
  )
}

function ConfirmDialog({ offer: o, mode, onDone }: { offer: ExamOffer; mode: 'register' | 'auto'; onDone: () => void }) {
  const register = useRegisterExam()
  const auto = useExamAuto()
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null)
  const busy = register.isPending || auto.isPending
  const done = result?.ok && (mode === 'auto' || o.state === 'registered')

  const run = (dryRun: boolean) => {
    setResult(null)
    register.mutate(
      { offer: o, dryRun },
      {
        onSuccess: (r) => setResult({ ok: true, message: r.last_message ?? t('exams.state.registered') }),
        onError: (e) => setResult({ ok: false, message: e.message }),
      },
    )
  }
  const arm = () =>
    auto.mutate(
      { offer: o, on: true },
      { onSuccess: () => setResult({ ok: true, message: t('exams.armedMessage') }), onError: (e) => setResult({ ok: false, message: e.message }) },
    )

  return (
    <DialogContent
      title={mode === 'auto' ? t('exams.autoTitle') : t('exams.confirmTitle')}
      description={mode === 'auto' ? t('exams.autoHint') : t('exams.confirmHint')}
      footer={
        done ? (
          <Button variant="primary" onClick={onDone}>
            {t('exams.close')}
          </Button>
        ) : mode === 'auto' ? (
          <Button variant="primary" disabled={busy} onClick={arm}>
            {busy && <Spinner />}
            {t('exams.autoConfirm')}
          </Button>
        ) : (
          <>
            <Button variant="ghost" disabled={busy} onClick={() => run(true)}>
              {t('exams.testRun')}
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => run(false)}>
              {busy && <Spinner />}
              {t('exams.registerNow')}
            </Button>
          </>
        )
      }
    >
      <dl className="well grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 rounded-lg p-3 text-sm">
        <Field label={t('exams.f.exam')}>{o.title}</Field>
        <Field label={t('exams.f.course')}>
          <span className="font-mono">{o.lva_number}</span> · {o.semester}
        </Field>
        <Field label={t('exams.f.date')}>{when(o)}</Field>
        <Field label={t('exams.f.place')}>{o.location || '–'}</Field>
        {o.note && <Field label={t('exams.f.note')}>{o.note}</Field>}
        {mode === 'register' && <Field label={t('exams.f.programme')}>{o.skz_label || '–'}</Field>}
        {mode === 'auto' && <Field label={t('exams.f.opens')}>{o.window_start ? stamp(o.window_start) : '–'}</Field>}
        {o.signoff_until && <Field label={t('exams.f.signoff')}>{stamp(o.signoff_until)}</Field>}
      </dl>
      {busy && mode === 'register' && <p className="mt-3 text-xs text-fg-muted">{t('exams.working')}</p>}
      {result && (
        <p className={cn('mt-3 flex items-start gap-1.5 text-sm', result.ok ? 'text-positive' : 'text-negative')}>
          {result.ok ? <Check className="mt-0.5 h-4 w-4 shrink-0" /> : <X className="mt-0.5 h-4 w-4 shrink-0" />}
          {result.message}
        </p>
      )}
    </DialogContent>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-fg-muted">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </>
  )
}

function when(o: ExamOffer) {
  const start = parseUtc(o.starts_at)
  const day = start.toLocaleDateString(undefined, { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' })
  const hm = (d: Date) => d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  const midnight = start.getHours() === 0 && start.getMinutes() === 0 && !o.ends_at
  if (midnight) return day
  return o.ends_at ? `${day} ${hm(start)}–${hm(parseUtc(o.ends_at))}` : `${day} ${hm(start)}`
}

function stamp(value: string) {
  return parseUtc(value).toLocaleString(undefined, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}
