import { ShieldCheck, ShieldOff } from 'lucide-react'
import QRCode from 'qrcode'
import { useState, type FormEvent } from 'react'

import { useMe } from '@/api/hooks'
import { startTotpSetup, useDisableTotp, useEnableTotp } from '@/api/hub'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'

import { Card, Row } from './parts'

type Setup = { secret: string; uri: string; qr: string }

export function SecurityCard() {
  const { data: me } = useMe()
  const [setup, setSetup] = useState<Setup | null>(null)
  const [recovery, setRecovery] = useState<string[] | null>(null)
  const [disableOpen, setDisableOpen] = useState(false)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const enabled = me?.totp_enabled ?? false

  const begin = async () => {
    setStarting(true)
    setError(null)
    try {
      const s = await startTotpSetup()
      const qr = await QRCode.toString(s.uri, { type: 'svg', margin: 1, width: 192 })
      setSetup({ ...s, qr })
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setStarting(false)
    }
  }

  return (
    <Card title={t('settings.security')}>
      <Row
        icon={enabled ? <ShieldCheck className="h-4 w-4" /> : <ShieldOff className="h-4 w-4" />}
        title={t('settings.twoFactor')}
        hint={enabled ? t('settings.twoFactorOn') : t('settings.twoFactorOff')}
      >
        {enabled ? (
          <Button variant="outline" size="sm" onClick={() => setDisableOpen(true)}>
            {t('settings.twoFactorDisable')}
          </Button>
        ) : (
          <Button variant="outline" size="sm" onClick={begin} disabled={starting}>
            {starting ? <Spinner /> : null} {t('settings.twoFactorEnable')}
          </Button>
        )}
      </Row>
      {error && <p className="mt-3 text-sm text-negative">{error}</p>}
      <SetupDialog setup={setup} onClose={() => setSetup(null)} onEnabled={(codes) => { setSetup(null); setRecovery(codes) }} />
      <RecoveryDialog codes={recovery} onClose={() => setRecovery(null)} />
      <DisableDialog open={disableOpen} onOpenChange={setDisableOpen} />
    </Card>
  )
}

function SetupDialog({ setup, onClose, onEnabled }: { setup: Setup | null; onClose: () => void; onEnabled: (codes: string[]) => void }) {
  const enable = useEnableTotp()
  const [code, setCode] = useState('')

  const submit = (e: FormEvent) => {
    e.preventDefault()
    enable.mutate(code, {
      onSuccess: (r) => {
        setCode('')
        onEnabled(r.recovery_codes)
      },
    })
  }

  return (
    <Dialog open={setup !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={t('settings.twoFactor')} description={t('settings.twoFactorScan')}>
        {setup && (
          <form onSubmit={submit} className="space-y-4">
            {/* The SVG comes from the qrcode library, built from the server's otpauth URI. */}
            <div className="mx-auto w-48 rounded-lg bg-white p-2" dangerouslySetInnerHTML={{ __html: setup.qr }} />
            <p className="text-center text-xs text-fg-muted">
              {t('settings.twoFactorKey')}: <code className="font-mono text-fg select-all">{setup.secret.match(/.{1,4}/g)?.join(' ')}</code>
            </p>
            <Field label={t('settings.twoFactorConfirm')}>
              <Input inputMode="numeric" autoComplete="one-time-code" autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
            </Field>
            {enable.error && <p className="text-sm text-negative">{enable.error.message}</p>}
            <Button type="submit" variant="primary" className="w-full" disabled={enable.isPending || code.replace(/\D/g, '').length !== 6}>
              {enable.isPending ? <Spinner /> : t('settings.twoFactorConfirmButton')}
            </Button>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

function RecoveryDialog({ codes, onClose }: { codes: string[] | null; onClose: () => void }) {
  return (
    <Dialog open={codes !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title={t('settings.recoveryTitle')}
        description={t('settings.recoveryHint')}
        footer={
          <Button variant="primary" onClick={onClose}>
            {t('settings.recoveryDone')}
          </Button>
        }
      >
        <ul className="grid grid-cols-2 gap-2 rounded-lg bg-bg-sunken p-3 font-mono text-sm select-all">
          {codes?.map((c) => <li key={c}>{c}</li>)}
        </ul>
      </DialogContent>
    </Dialog>
  )
}

function DisableDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const disable = useDisableTotp()
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')

  const submit = (e: FormEvent) => {
    e.preventDefault()
    disable.mutate(
      { password, code },
      {
        onSuccess: () => {
          setPassword('')
          setCode('')
          onOpenChange(false)
        },
      },
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={t('settings.disableTitle')} description={t('settings.disableHint')}>
        <form onSubmit={submit} className="space-y-4">
          <Field label={t('login.password')}>
            <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Field label={t('login.code')}>
            <Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          {disable.error && <p className="text-sm text-negative">{disable.error.message}</p>}
          <Button type="submit" variant="primary" className="w-full" disabled={disable.isPending || !password || !code}>
            {disable.isPending ? <Spinner /> : t('settings.twoFactorDisable')}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
