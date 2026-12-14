import { ArrowLeft, ExternalLink } from 'lucide-react'
import { useNavigate, useSearchParams } from 'react-router'

import { useLhStatus } from '@/api/hub'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'

/** LearnHarness inside Drift's window, for the installed app (a link to another site would
 *  leave it for the browser). Only LearnHarness's own address is ever framed. */
export function LearnHarnessPage() {
  const { data: status } = useLhStatus()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const base = status?.url?.replace(/\/$/, '')
  const asked = params.get('u') ?? ''
  const url = base && (asked === base || asked.startsWith(`${base}/`)) ? asked : base

  return (
    <div className="flex h-[calc(100dvh-3.5rem-env(safe-area-inset-bottom))] flex-col md:h-dvh">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b bg-bg px-2 md:px-3">
        <Button variant="ghost" size="icon-sm" onClick={() => (window.history.length > 1 ? navigate(-1) : navigate('/'))} aria-label={t('common.back')}>
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <h1 className="flex-1 truncate text-sm font-semibold">{t('lh.title')}</h1>
        {url && (
          <Button variant="ghost" size="sm" asChild>
            <a href={url} target="_blank" rel="noopener">
              <ExternalLink className="h-4 w-4" /> <span className="hidden sm:inline">{t('lh.openInBrowser')}</span>
            </a>
          </Button>
        )}
      </header>
      {url ? (
        <iframe key={url} src={url} title={t('lh.title')} className="min-h-0 w-full flex-1 border-0 bg-bg" allow="clipboard-read; clipboard-write; microphone; fullscreen" />
      ) : (
        <div className="flex flex-1 items-center justify-center text-fg-muted">{status ? t('lh.off') : <Spinner />}</div>
      )}
    </div>
  )
}
