import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'

import { ApiError } from '@/api/client'
import { useLogin, useMe } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { Input, Label } from '@/components/ui/input'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'

export function LoginPage() {
  const { data: user } = useMe()
  const login = useLogin()
  const navigate = useNavigate()
  const location = useLocation() as { state?: { from?: string }; search: string }
  // Set by the LearnHarness gate: after login, continue the handoff on the server.
  const next = new URLSearchParams(location.search).get('next')
  const serverNext = next && next.startsWith('/api/lh/handoff') ? next : null
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  // Second step: the password was right and the server asks for the authenticator code.
  const [needsCode, setNeedsCode] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (user && serverNext) {
    window.location.replace(serverNext)
    return null
  }
  if (user) return <Navigate to={location.state?.from ?? '/'} replace />

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    login.mutate(needsCode ? { password, code } : { password }, {
      onSuccess: () => (serverNext ? window.location.replace(serverNext) : navigate(location.state?.from ?? '/', { replace: true })),
      onError: (err) => {
        if (err instanceof ApiError && err.status === 429) return setError(t('login.tooMany'))
        if (err instanceof ApiError && err.detail === 'code_required') return setNeedsCode(true)
        setError(needsCode ? t('login.wrongCode') : t('login.wrong'))
      },
    })
  }

  const back = () => {
    setNeedsCode(false)
    setCode('')
    setPassword('')
    setError(null)
  }

  return (
    <div className="flex min-h-dvh items-center justify-center bg-bg px-4">
      <div className="w-full max-w-sm animate-rise">
        <div className="mb-8 flex flex-col items-center gap-3 text-center">
          <img src="/icon.svg" alt="" className="h-12 w-12 rounded-2xl" />
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{needsCode ? t('login.codeTitle') : t('login.title')}</h1>
            <p className="mt-1 text-sm text-fg-muted">{needsCode ? t('login.codeSubtitle') : t('login.subtitle')}</p>
          </div>
        </div>
        <form onSubmit={submit} className="space-y-4 card p-5">
          {needsCode ? (
            <div>
              <Label htmlFor="code">{t('login.code')}</Label>
              <Input id="code" autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required />
            </div>
          ) : (
            <div>
              <Label htmlFor="password">{t('login.password')}</Label>
              <Input id="password" type="password" autoFocus autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
          )}
          {error && <p className="text-sm text-negative">{error}</p>}
          <Button type="submit" variant="primary" size="lg" className="w-full" disabled={login.isPending || !password || (needsCode && !code)}>
            {login.isPending ? <Spinner /> : t('login.submit')}
          </Button>
          {needsCode && (
            <Button variant="ghost" size="sm" className="w-full" onClick={back}>
              {t('login.back')}
            </Button>
          )}
        </form>
      </div>
    </div>
  )
}
