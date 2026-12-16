// Save the material you need to this device: the subject's PDFs (all ticked) plus, optionally,
// Moodle PDFs that are not in Drift yet (fetched into the subject first). One PDF downloads as
// itself, several as one ZIP.
import { Download } from 'lucide-react'
import { useState } from 'react'

import { documentDownloadUrl, documentsArchiveUrl, saveToDevice, useDocuments } from '@/api/documents'
import { type Course, type CourseFile, useCourseFiles, useImportFile } from '@/api/study'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Checkbox, Spinner } from '@/components/ui/misc'
import { t } from '@/i18n'

const fetchable = (f: CourseFile) => !f.document_id && f.outcome !== 'not_pdf' && f.outcome !== 'too_large'

export function DownloadDialog({ open, onOpenChange, subjectId, courses }: { open: boolean; onOpenChange: (v: boolean) => void; subjectId: number; courses?: Course[] }) {
  const { data: docs } = useDocuments(subjectId)
  const importFile = useImportFile()
  const [skip, setSkip] = useState<Set<number>>(new Set())
  const [moodle, setMoodle] = useState<Map<number, string>>(new Map())
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [failed, setFailed] = useState<string[]>([])

  const reset = (v: boolean) => {
    if (progress) return
    if (!v) {
      setSkip(new Set())
      setMoodle(new Map())
      setFailed([])
    }
    onOpenChange(v)
  }

  const chosen = (docs ?? []).filter((d) => !skip.has(d.id))
  const count = chosen.length + moodle.size
  const mb = chosen.reduce((sum, d) => sum + d.size_bytes, 0) / 1e6
  const withFiles = (courses ?? []).filter((c) => c.file_count > 0 && c.subject_id === subjectId)

  const toggleDoc = (id: number, on: boolean) => {
    const next = new Set(skip)
    if (on) next.delete(id)
    else next.add(id)
    setSkip(next)
  }
  const toggleFile = (f: CourseFile, on: boolean) => {
    const next = new Map(moodle)
    if (on) next.set(f.id, f.name)
    else next.delete(f.id)
    setMoodle(next)
  }

  const download = async () => {
    const ids = chosen.map((d) => d.id)
    const missed: string[] = []
    let done = 0
    for (const [id, name] of moodle) {
      setProgress({ done, total: moodle.size })
      try {
        const f = await importFile.mutateAsync(id)
        if (f.document_id) ids.push(f.document_id)
        else missed.push(name)
      } catch {
        missed.push(name)
      }
      done += 1
    }
    setProgress(null)
    setMoodle(new Map())
    setFailed(missed)
    if (ids.length === 1) saveToDevice(documentDownloadUrl(ids[0]))
    else if (ids.length > 1) saveToDevice(documentsArchiveUrl(subjectId, skip.size === 0 && ids.length === (docs ?? []).length ? undefined : ids))
    if (missed.length === 0) reset(false)
  }

  return (
    <Dialog open={open} onOpenChange={reset}>
      <DialogContent
        title={t('download.title')}
        description={t('download.hint')}
        footer={
          <>
            <Button variant="ghost" onClick={() => reset(false)} disabled={!!progress}>{t('common.cancel')}</Button>
            <Button variant="primary" onClick={download} disabled={count === 0 || !!progress}>
              {progress ? <Spinner /> : <Download className="h-4 w-4" />}
              {progress ? t('download.fetching', { done: progress.done + 1, total: progress.total }) : count === 1 ? t('download.one') : t('download.many', { n: count })}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {docs && docs.length === 0 && withFiles.length === 0 && <p className="text-sm text-fg-muted">{t('download.empty')}</p>}
          {docs && docs.length > 0 && (
            <div className="well rounded-lg p-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="label">{t('download.inDrift')}</p>
                <div className="flex items-center gap-2 text-xs text-fg-muted">
                  {mb > 0 && <span className="tabular-nums">{t('download.size', { size: mb < 10 ? mb.toFixed(1) : Math.round(mb) })}</span>}
                  <button type="button" className="hover:text-fg" onClick={() => setSkip(skip.size ? new Set() : new Set(docs.map((d) => d.id)))}>
                    {skip.size ? t('download.all') : t('download.none')}
                  </button>
                </div>
              </div>
              <ul className="max-h-56 space-y-1.5 overflow-y-auto">
                {docs.map((d) => (
                  <li key={d.id}>
                    <Checkbox id={`dl-doc-${d.id}`} checked={!skip.has(d.id)} onCheckedChange={(on) => toggleDoc(d.id, on)} label={<span className="break-words">{d.title}</span>} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          {open && withFiles.length > 0 && (
            <MoodleFiles courses={withFiles} picked={moodle} onToggle={toggleFile} />
          )}
          {count === 0 && docs && (docs.length > 0 || withFiles.length > 0) && <p className="text-xs text-fg-muted">{t('download.nothing')}</p>}
          {failed.length > 0 && <p className="text-sm text-negative">{t('download.failed', { names: failed.join(', ') })}</p>}
        </div>
      </DialogContent>
    </Dialog>
  )
}

function MoodleFiles({ courses, picked, onToggle }: { courses: Course[]; picked: Map<number, string>; onToggle: (f: CourseFile, on: boolean) => void }) {
  return (
    <div className="well rounded-lg p-3">
      <p className="label">{t('download.fromMoodle')}</p>
      <p className="mb-2 text-xs text-fg-muted">{t('download.moodleHint')}</p>
      <div className="max-h-56 space-y-3 overflow-y-auto">
        {courses.map((c) => (
          <CourseList key={c.id} course={c} showTitle={courses.length > 1} picked={picked} onToggle={onToggle} />
        ))}
      </div>
    </div>
  )
}

function CourseList({ course, showTitle, picked, onToggle }: { course: Course; showTitle: boolean; picked: Map<number, string>; onToggle: (f: CourseFile, on: boolean) => void }) {
  const { data: files } = useCourseFiles(course.id, true)
  if (!files) return <Spinner />
  const open = files.filter(fetchable)
  if (open.length === 0) return null
  return (
    <div>
      {showTitle && <p className="mb-1 text-xs text-fg-muted">{course.title}</p>}
      <ul className="space-y-1.5">
        {open.map((f) => (
          <li key={f.id}>
            <Checkbox id={`dl-file-${f.id}`} checked={picked.has(f.id)} onCheckedChange={(on) => onToggle(f, on)} label={<span className="break-words">{f.name}</span>} />
          </li>
        ))}
      </ul>
    </div>
  )
}
