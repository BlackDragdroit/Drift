// Study hub: courses, dates and grades synced from JKU (KUSSS + Moodle).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from './client'
import type { components } from './schema'

type S = components['schemas']
export type StudyStatus = S['StudyStatusOut']
export type Course = S['CourseOut']
export type StudyEvent = S['StudyEventOut']
export type GradesOverview = S['GradesOut']
export type GradeRow = S['GradeOut']
export type CourseFile = S['CourseFileOut']
export type ExamOffer = S['ExamOfferOut']

export const studyKeys = {
  all: ['study'] as const,
  status: ['study', 'status'] as const,
  courses: (subjectId?: number) => ['study', 'courses', subjectId ?? 'all'] as const,
  events: (params: EventParams) => ['study', 'events', params] as const,
  grades: ['study', 'grades'] as const,
  files: (courseId: number) => ['study', 'files', courseId] as const,
  offers: ['study', 'offers'] as const,
}

export type EventParams = { days?: number; include_lectures?: boolean; include_done?: boolean; subject_id?: number; start?: string; end?: string }

export function useStudyStatus() {
  return useQuery({
    queryKey: studyKeys.status,
    queryFn: async () => unwrap(await api.GET('/api/study/status')) as StudyStatus,
    // While a sync runs, poll; when it ends, refresh everything it wrote.
    refetchInterval: (q) => (q.state.data?.running ? 2500 : false),
  })
}

export function useCourses(subjectId?: number, enabled = true) {
  return useQuery({
    queryKey: studyKeys.courses(subjectId),
    queryFn: async () => unwrap(await api.GET('/api/study/courses', { params: { query: { subject_id: subjectId } } })) as Course[],
    enabled,
  })
}

export function useStudyEvents(params: EventParams, enabled = true) {
  return useQuery({
    queryKey: studyKeys.events(params),
    queryFn: async () => unwrap(await api.GET('/api/study/events', { params: { query: params } })) as StudyEvent[],
    enabled,
  })
}

export function useGrades(enabled = true) {
  return useQuery({ queryKey: studyKeys.grades, queryFn: async () => unwrap(await api.GET('/api/study/grades')) as GradesOverview, enabled })
}

export function useLinkCourse() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, subjectId }: { id: number; subjectId: number | null }) =>
      unwrap(await api.PATCH('/api/study/courses/{course_id}', { params: { path: { course_id: id } }, body: { subject_id: subjectId } })) as Course,
    onSuccess: () => qc.invalidateQueries({ queryKey: studyKeys.all }),
  })
}

export function useMarkEventDone() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, done }: { id: number; done: boolean }) =>
      unwrap(await api.PATCH('/api/study/events/{event_id}', { params: { path: { event_id: id } }, body: { done } })) as StudyEvent,
    onSuccess: () => qc.invalidateQueries({ queryKey: studyKeys.all }),
  })
}

export function useSyncNow() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      unwrap(await api.POST('/api/tasks/{name}/run', { params: { path: { name: 'jku_sync' } } }))
    },
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: studyKeys.status }), 400),
  })
}

/** The sync touches study data, plans (exam dates) and documents (Moodle files): refresh all. */
export function invalidateAfterSync(qc: ReturnType<typeof useQueryClient>) {
  return qc.invalidateQueries()
}

export function useCourseFiles(courseId: number, enabled: boolean) {
  return useQuery({
    queryKey: studyKeys.files(courseId),
    queryFn: async () => unwrap(await api.GET('/api/study/courses/{course_id}/files', { params: { path: { course_id: courseId } } })) as CourseFile[],
    enabled,
  })
}

/** Downloads the file from Moodle into the linked subject's documents (takes a login if needed). */
export function useImportFile() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: number) => unwrap(await api.POST('/api/study/files/{file_id}/import', { params: { path: { file_id: id } } })) as CourseFile,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['study', 'files'] })
      qc.invalidateQueries({ queryKey: ['documents'] })
    },
  })
}

export function useExamOffers() {
  return useQuery({ queryKey: studyKeys.offers, queryFn: async () => unwrap(await api.GET('/api/study/exam-offers')) as ExamOffer[] })
}

/** Registers in KUSSS for exactly this exam date (`key` is what the learner confirmed); `dryRun` sends nothing. */
export function useRegisterExam() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ offer, dryRun }: { offer: ExamOffer; dryRun: boolean }) =>
      unwrap(
        await api.POST('/api/study/exam-offers/{offer_id}/register', {
          params: { path: { offer_id: offer.id } },
          body: { key: offer.key, dry_run: dryRun },
        }),
      ) as ExamOffer,
    onSettled: () => qc.invalidateQueries({ queryKey: studyKeys.all }),
  })
}

export function useExamAuto() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ offer, on }: { offer: ExamOffer; on: boolean }) =>
      unwrap(await api.PUT('/api/study/exam-offers/{offer_id}/auto', { params: { path: { offer_id: offer.id } }, body: { key: offer.key, on } })) as ExamOffer,
    onSettled: () => qc.invalidateQueries({ queryKey: studyKeys.offers }),
  })
}

/** Creates subjects named after courses (one per title) and links the courses to them. */
export function useSubjectsFromCourses() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (courseIds?: number[]) =>
      unwrap(await api.POST('/api/study/subjects-from-courses', { body: { course_ids: courseIds ?? null } })) as S['SubjectsFromCoursesOut'],
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: studyKeys.all })
      qc.invalidateQueries({ queryKey: ['subjects'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
}
