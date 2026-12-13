import { GraduationCap } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { useConnections, useDeleteConnection, useSaveConnection, type ExternalAccount } from '@/api/hub'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'
import { cn, parseUtc } from '@/lib/utils'

import { Card } from './parts'

const statusTone: Record<string, string> = { ok: 'text-positive', warning: 'text-warning', error: 'text-negative', untested: 'text-fg-muted' }

export function ConnectionsCard() {
  const { data } = useConnections()
  if (!data) return null
  return (
    <Card title={t('settings.connections')}>
      <p className="mb-4 text-sm text-fg-muted">{data.available ? t('settings.connectionsHint') : t('settings.connectionsOff')}</p>
      {data.available &&
        Object.entries(data.providers).map(([provider, name]) => (
          <ConnectionForm key={provider} provider={provider} name={name} account={data.accounts.find((a) => a.provider === provider)} />
        ))}
    </Card>
  )
}

function ConnectionForm({ provider, name, account }: { provider: string; name: string; account?: ExternalAccount }) {
  const save = useSaveConnection()
  const remove = useDeleteConnection()
  const [username, setUsername] = useState(account?.username ?? '')
  const [password, setPassword] = useState('')

  const submit = (e: FormEvent) => {
    e.preventDefault()
    save.mutate({ provider, username: username.trim(), password }, { onSuccess: () => setPassword('') })
  }

  const status = account?.status as keyof typeof statusTone | undefined
  return (
    <form onSubmit={submit} className="well space-y-3 rounded-lg p-3">
      <div className="flex flex-wrap items-center gap-2">
        <GraduationCap className="h-4 w-4 text-fg-muted" />
        <p className="flex-1 text-sm font-medium">{name}</p>
        {account && status && (
          <span className={cn('text-xs', statusTone[status])}>
            {t(`settings.status.${status}` as 'settings.status.ok')}
            {account.last_ok_at && ` · ${t('settings.lastOk', { date: parseUtc(account.last_ok_at).toLocaleString() })}`}
          </span>
        )}
      </div>
      {account?.last_error && (account.status === 'error' || account.status === 'warning') && (
        <p className={cn('text-xs whitespace-pre-line', account.status === 'error' ? 'text-negative' : 'text-fg-muted')}>{account.last_error}</p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t('settings.username')}>
          <Input autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="k12345678" />
        </Field>
        <Field label={t('login.password')}>
          <Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder={account ? t('settings.passwordKeep') : ''} />
        </Field>
      </div>
      {save.error && <p className="text-sm text-negative">{save.error.message}</p>}
      <div className="flex gap-2">
        <Button type="submit" variant="outline" size="sm" disabled={save.isPending || !username.trim() || (!account && !password)}>
          {save.isPending ? <Spinner /> : null} {t('settings.save')}
        </Button>
        {account && (
          <Button variant="ghost" size="sm" disabled={remove.isPending} onClick={() => confirm(t('settings.removeConfirm', { name })) && remove.mutate(provider)}>
            {t('settings.remove')}
          </Button>
        )}
      </div>
    </form>
  )
}
