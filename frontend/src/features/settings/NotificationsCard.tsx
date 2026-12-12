import { Bell, BellOff } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'
import { disablePush, enablePush, pushState, sendTestPush, type PushState } from '@/lib/push'

import { Card, Row } from './parts'

export function NotificationsCard() {
  const [state, setState] = useState<PushState | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    pushState().then(setState, () => setState('unsupported'))
  }, [])

  const act = async (fn: () => Promise<PushState | number>) => {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      const r = await fn()
      if (typeof r === 'number') setMessage(t('settings.notificationsSent', { n: r }))
      else setState(r)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  const hint =
    state === 'unsupported' ? t('settings.notificationsUnsupported') : state === 'blocked' ? t('settings.notificationsBlocked') : state === 'on' ? t('settings.notificationsOn') : t('settings.notificationsHint')

  return (
    <Card title={t('settings.notifications')}>
      <Row icon={state === 'on' ? <Bell className="h-4 w-4" /> : <BellOff className="h-4 w-4" />} title={t('settings.notifications')} hint={hint}>
        {busy && <Spinner />}
        {state === 'off' && (
          <Button variant="outline" size="sm" disabled={busy} onClick={() => act(enablePush)}>
            {t('settings.notificationsEnable')}
          </Button>
        )}
        {state === 'on' && (
          <>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => act(sendTestPush)}>
              {t('settings.notificationsTest')}
            </Button>
            <Button variant="ghost" size="sm" disabled={busy} onClick={() => act(disablePush)}>
              {t('settings.notificationsDisable')}
            </Button>
          </>
        )}
      </Row>
      {message && <p className="mt-3 text-sm text-positive">{message}</p>}
      {error && <p className="mt-3 text-sm text-negative">{error}</p>}
    </Card>
  )
}
