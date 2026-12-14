import { GraduationCap } from 'lucide-react'
import { Link } from 'react-router'

import { useStudyStatus } from '@/api/study'
import { PageHeader } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { EmptyState, Spinner } from '@/components/ui/misc'
import { ExamRegistrations } from '@/features/study/ExamRegistrations'
import { GradesCard } from '@/features/study/Grades'
import { t } from '@/i18n'

/** Exam dates with registration (KUSSS) beside the grades and ECTS so far. */
export function ExamsPage() {
  const { data: status } = useStudyStatus()
  return (
    <>
      <PageHeader title={t('exams.pageTitle')} />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6">
        {!status && (
          <div className="flex justify-center py-20 text-fg-muted">
            <Spinner className="h-5 w-5" />
          </div>
        )}
        {status && !status.connected && (
          <EmptyState
            icon={<GraduationCap className="h-8 w-8" />}
            title={t('study.notConnected')}
            hint={status.available ? t('study.notConnectedHint') : t('study.off')}
            action={
              status.available && (
                <Button variant="primary" asChild>
                  <Link to="/settings">{t('study.openSettings')}</Link>
                </Button>
              )
            }
          />
        )}
        {status?.connected && (
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
            <div className="min-w-0">
              <ExamRegistrations />
            </div>
            <GradesCard />
          </div>
        )}
      </main>
    </>
  )
}
