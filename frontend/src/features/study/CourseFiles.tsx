// A course's Moodle files (listed by the sync; PDFs added to the subject on demand) and the
// small external-link chip used beside courses.
import { Check, Download, ExternalLink, FileText, Plus } from 'lucide-react'
import { useState } from 'react'

import { documentDownloadUrl } from '@/api/documents'
import { type Course, useCourseFiles, useImportFile } from '@/api/study'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'

export function CourseFiles({ course }: { course: Course }) {
  const { data: files } = useCourseFiles(course.id, true)
  const add = useImportFile()
  const [error, setError] = useState<{ id: number; message: string } | null>(null)
  if (!files) return <Spinner />
  const sections = [...new Set(files.map((f) => f.section))]
  return (
    <div className="well w-full rounded-lg p-3">
      {!course.subject_id && <p className="mb-2 text-xs text-fg-muted">{t('study.filesLinkFirst')}</p>}
      {sections.map((section) => (
        <div key={section} className="mb-2 last:mb-0">
          {section && <p className="mb-1 label">{section}</p>}
          <ul className="space-y-0.5">
            {files
              .filter((f) => f.section === section)
              .map((f) => (
                <li key={f.id} className="flex items-center gap-2 text-sm">
                  <a href={f.url} target="_blank" rel="noreferrer" className="flex min-w-0 flex-1 items-center gap-1.5 truncate hover:underline">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
                    <span className="truncate">{f.name}</span>
                  </a>
                  {f.document_id ? (
                    <>
                      <span className="flex shrink-0 items-center gap-1 text-xs text-positive">
                        <Check className="h-3 w-3" />
                        <span className="hidden sm:inline">{t('study.inDocuments')}</span>
                      </span>
                      <Button variant="ghost" size="icon-sm" asChild>
                        <a href={documentDownloadUrl(f.document_id)} download aria-label={t('documents.downloadPdf')} title={t('documents.downloadPdf')}>
                          <Download className="h-3.5 w-3.5" />
                        </a>
                      </Button>
                    </>
                  ) : f.outcome === 'not_pdf' ? (
                    <span className="shrink-0 text-xs text-fg-subtle">{t('study.notPdf')}</span>
                  ) : (
                    course.subject_id && (
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={add.isPending}
                        onClick={() => {
                          setError(null)
                          add.mutate(f.id, { onError: (e) => setError({ id: f.id, message: e.message }) })
                        }}
                      >
                        {add.isPending && add.variables === f.id ? <Spinner /> : <Plus className="h-3.5 w-3.5" />}
                        <span className="hidden sm:inline">{t('study.addToDocuments')}</span>
                      </Button>
                    )
                  )}
                </li>
              ))}
          </ul>
        </div>
      ))}
      {error && <p className="mt-2 text-xs text-negative">{error.message}</p>}
    </div>
  )
}

export function ExternalChip({ href, label }: { href: string; label: string }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs text-fg-muted transition-colors hover:border-line-strong hover:text-fg">
      {label}
      <ExternalLink className="h-3 w-3" />
    </a>
  )
}

