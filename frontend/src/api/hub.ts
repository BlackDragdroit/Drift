// Study-hub foundations: two-factor login, connections, background tasks, push.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from './client'
import { keys } from './hooks'
import type { components } from './schema'

type S = components['schemas']
export type Connections = S['ConnectionsOut']
export type ExternalAccount = S['ExternalAccountOut']
export type TaskInfo = S['TaskOut']
export type SyncRun = S['SyncRunOut']

export const hubKeys = {
  connections: ['connections'] as const,
  tasks: ['tasks'] as const,
}

export async function startTotpSetup() {
  return unwrap(await api.POST('/api/auth/totp/setup')) as S['TotpSetupOut']
}

export function useEnableTotp() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (code: string) => unwrap(await api.POST('/api/auth/totp/enable', { body: { code } })) as S['TotpEnabledOut'],
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.me }),
  })
}

export function useDisableTotp() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: { password: string; code: string }) => {
      unwrap(await api.POST('/api/auth/totp/disable', { body }))
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.me }),
  })
}

export function useConnections() {
  return useQuery({ queryKey: hubKeys.connections, queryFn: async () => unwrap(await api.GET('/api/connections')) as Connections })
}

export function useSaveConnection() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ provider, username, password }: { provider: string; username: string; password?: string }) =>
      unwrap(await api.PUT('/api/connections/{provider}', { params: { path: { provider } }, body: { username, password: password || null } })) as ExternalAccount,
    onSuccess: () => qc.invalidateQueries({ queryKey: hubKeys.connections }),
  })
}

export function useDeleteConnection() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (provider: string) => {
      unwrap(await api.DELETE('/api/connections/{provider}', { params: { path: { provider } } }))
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: hubKeys.connections }),
  })
}

export function useTasks() {
  return useQuery({
    queryKey: hubKeys.tasks,
    queryFn: async () => unwrap(await api.GET('/api/tasks')) as TaskInfo[],
    // Poll while something runs, so the row flips from "Running" to its result by itself.
    refetchInterval: (q) => (q.state.data?.some((task) => task.running || task.last_run?.status === 'running') ? 2000 : false),
  })
}

export function useRunTask() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (name: string) => {
      unwrap(await api.POST('/api/tasks/{name}/run', { params: { path: { name } } }))
    },
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: hubKeys.tasks }), 300),
  })
}

// ----------------------------------------------------------------------------- LearnHarness

export type LhSession = S['LhSessionOut']

export const lhKeys = {
  status: ['lh', 'status'] as const,
  sessions: (params: { subject_id?: number; node_id?: number }) => ['lh', 'sessions', params] as const,
}

export function useLhStatus() {
  return useQuery({ queryKey: lhKeys.status, queryFn: async () => unwrap(await api.GET('/api/lh/status')) as S['LhStatusOut'], staleTime: 5 * 60_000 })
}

export function useLhSessions(params: { subject_id?: number; node_id?: number }, enabled = true) {
  return useQuery({
    queryKey: lhKeys.sessions(params),
    queryFn: async () => unwrap(await api.GET('/api/lh/sessions', { params: { query: params } })) as LhSession[],
    enabled,
    // LearnHarness works in the background; keep the state fresh while the page is open.
    refetchInterval: 15_000,
  })
}

export function useCreateLhSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: S['LhSessionIn']) => unwrap(await api.POST('/api/lh/sessions', { body })) as LhSession,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['lh', 'sessions'] }),
  })
}

export async function fetchLhPlan(sessionId: number) {
  return (unwrap(await api.GET('/api/lh/sessions/{session_id}/plan', { params: { path: { session_id: sessionId } } })) as S['LhPlanOut']).content
}

export function useMarkLhImported() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ sessionId, planId }: { sessionId: number; planId: number }) => {
      unwrap(await api.POST('/api/lh/sessions/{session_id}/imported', { params: { path: { session_id: sessionId } }, body: { plan_id: planId } }))
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['lh', 'sessions'] }),
  })
}

export function useForgetLhSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (sessionId: number) => {
      unwrap(await api.DELETE('/api/lh/sessions/{session_id}', { params: { path: { session_id: sessionId } } }))
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['lh', 'sessions'] }),
  })
}

/** Open a tab synchronously on the click (popup blockers), then point it at LearnHarness. */
/** True in the installed app (standalone window), where links to LearnHarness's own site would
 *  open in the browser instead; there Drift shows LearnHarness in its own window. */
export function isInstalledApp() {
  return window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true
}

/** Drift's in-app view of a LearnHarness address. */
export function lhViewPath(url: string) {
  return `/learnharness?u=${encodeURIComponent(url)}`
}

/** Where a new session opens: a tab opened right away (inside the click, so it is not blocked),
 *  or in the installed app Drift's own LearnHarness view. */
export function openPendingTab(navigate: (to: string) => void) {
  if (isInstalledApp()) return { go: (url: string) => navigate(lhViewPath(url)), close: () => {} }
  const tab = window.open('about:blank', '_blank')
  if (tab) tab.opener = null
  return {
    // Popup blocked: go there in this tab instead.
    go: (url: string) => (tab ? (tab.location.href = url) : window.location.assign(url)),
    close: () => tab?.close(),
  }
}
