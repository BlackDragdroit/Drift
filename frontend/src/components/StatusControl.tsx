import { Check, CheckCheck, Circle, CircleDashed, type LucideProps } from 'lucide-react'

import type { Status } from '@/api/types'
import { t } from '@/i18n'
import { cn, STATUS_COLOR, STATUS_ORDER } from '@/lib/utils'

// Status is always shape plus hue, so it reads without colour too.
const ICONS: Record<Status, React.ComponentType<LucideProps>> = {
  not_started: Circle,
  in_progress: CircleDashed,
  understood: Check,
  mastered: CheckCheck,
}

export function StatusIcon({ status, className, ...props }: { status: Status; className?: string } & LucideProps) {
  const Icon = ICONS[status]
  return <Icon className={cn('h-4 w-4', className)} style={{ color: STATUS_COLOR[status] }} strokeWidth={status === 'not_started' ? 2 : 2.5} {...props} />
}

/** A filled dot for started topics, a hollow ring for untouched ones. */
export function StatusDot({ status, className }: { status: Status; className?: string }) {
  const hollow = status === 'not_started'
  return (
    <span
      className={cn('inline-block h-2.5 w-2.5 shrink-0 rounded-full', hollow && 'border-[1.5px]', className)}
      style={hollow ? { borderColor: STATUS_COLOR[status] } : { background: STATUS_COLOR[status] }}
      aria-hidden
    />
  )
}

/** "Ready": every required prerequisite is done. Marked in ink, never in a hue, so it is not read as a status. */
export function ReadyMark({ className }: { className?: string }) {
  return <span className={cn('inline-flex shrink-0 rounded-full border border-fg-muted px-1.5 text-[11px] leading-[16px] font-medium text-fg', className)}>{t('status.readyShort')}</span>
}

/** Segmented control to set a node's status. */
export function StatusSegmented({ value, onChange, size = 'md', disabled }: { value: Status; onChange: (s: Status) => void; size?: 'sm' | 'md'; disabled?: boolean }) {
  return (
    <div className="@container w-full">
      <div className={cn('grid grid-cols-2 gap-0.5 rounded-2xl bg-bg-sunken p-0.5 @sm:grid-cols-4 @sm:rounded-full', size === 'sm' ? 'text-[11px]' : 'text-xs')} role="radiogroup">
      {STATUS_ORDER.map((s) => {
        const active = s === value
        return (
          <button
            key={s}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={disabled}
            onClick={() => onChange(s)}
            className={cn(
              'flex min-w-0 items-center justify-center gap-1.5 rounded-[14px] px-1 font-medium whitespace-nowrap transition-colors @sm:gap-1 @sm:rounded-full',
              size === 'sm' ? 'h-7' : 'h-10 @sm:h-8',
              active ? 'bg-bg-active text-fg' : 'text-fg-muted hover:text-fg',
            )}
          >
            <StatusIcon status={s} className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{t(`status.${s}`)}</span>
          </button>
        )
      })}
      </div>
    </div>
  )
}
