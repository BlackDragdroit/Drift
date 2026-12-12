// Web Push for this device: subscribe through the service worker, register with the server.
import { api, unwrap } from '@/api/client'

export type PushState = 'unsupported' | 'blocked' | 'off' | 'on'

export function pushSupported() {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
}

async function registration() {
  return (await navigator.serviceWorker.getRegistration()) ?? navigator.serviceWorker.register('/sw.js')
}

export async function pushState(): Promise<PushState> {
  if (!pushSupported()) return 'unsupported'
  if (Notification.permission === 'denied') return 'blocked'
  const sub = await (await registration()).pushManager.getSubscription()
  return sub ? 'on' : 'off'
}

function keyBytes(base64url: string) {
  const b64 = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
}

export async function enablePush(): Promise<PushState> {
  if (!pushSupported()) return 'unsupported'
  if ((await Notification.requestPermission()) !== 'granted') return 'blocked'
  const { public_key } = unwrap(await api.GET('/api/push/key'))
  const reg = await registration()
  const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) }))
  const json = sub.toJSON() as { endpoint: string; keys: { p256dh: string; auth: string } }
  unwrap(await api.POST('/api/push/subscriptions', { body: { endpoint: json.endpoint, keys: json.keys } }))
  return 'on'
}

export async function disablePush(): Promise<PushState> {
  const sub = await (await registration()).pushManager.getSubscription()
  if (sub) {
    unwrap(await api.POST('/api/push/subscriptions/remove', { body: { endpoint: sub.endpoint } }))
    await sub.unsubscribe()
  }
  return 'off'
}

export async function sendTestPush() {
  return unwrap(await api.POST('/api/push/test')).sent
}
