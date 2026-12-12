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
