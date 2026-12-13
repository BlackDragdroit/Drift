import { t } from '@/i18n'
import { parseUtc } from '@/lib/utils'

import type { StudyEvent } from '@/api/study'

export function localDay(iso: string) {
  const d = parseUtc(iso)
  return new Date(d.getFullYear(), d.getMonth(), d.getDate())
}

export function groupByDay(events: StudyEvent[]): [string, StudyEvent[]][] {
  const out = new Map<string, StudyEvent[]>()
  for (const e of events) {
    const key = localDay(e.starts_at).toDateString()
    out.set(key, [...(out.get(key) ?? []), e])
  }
  return [...out.entries()]
}

export function dayLabel(iso: string) {
  const day = localDay(iso)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const diff = Math.round((day.getTime() - today.getTime()) / 86_400_000)
  if (diff === 0) return t('study.today')
  if (diff === 1) return t('study.tomorrow')
  return day.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', ...(diff > 300 ? { year: 'numeric' } : {}) })
}

export function relative(date: Date) {
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
  const minutes = Math.round((date.getTime() - Date.now()) / 60_000)
  if (Math.abs(minutes) < 60) return rtf.format(minutes, 'minute')
  const hours = Math.round(minutes / 60)
  if (Math.abs(hours) < 36) return rtf.format(hours, 'hour')
  return rtf.format(Math.round(hours / 24), 'day')
}
