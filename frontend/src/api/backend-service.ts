import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

export type PilotPayload = Record<string, unknown>

export async function pilotRequest<T = any>(path: string, payload?: PilotPayload): Promise<T> {
  const response = await request(path, {
    method: payload === undefined ? 'GET' : 'POST',
    body: payload === undefined ? undefined : JSON.stringify(payload),
  })
  return await response.json() as T
}

export function listPilotReleases() {
  return pilotRequest<{ items: any[]; total: number }>('/api/pilot-deploy/releases')
}

export function getPilotRelease(releaseId: string | number) {
  return pilotRequest<any>(`/api/pilot-deploy/releases/${releaseId}`)
}

export function createPilotRelease(payload: PilotPayload) {
  return pilotRequest<any>('/api/pilot-deploy/releases', payload)
}

export function confirmPilotNode(releaseId: string | number, payload: PilotPayload) {
  return pilotRequest<any>(`/api/pilot-deploy/releases/${releaseId}/confirm`, payload)
}

export function expandPilotRelease(releaseId: string | number, payload: PilotPayload = {}) {
  return pilotRequest<any>(`/api/pilot-deploy/releases/${releaseId}/expand`, payload)
}

export function retryPilotRelease(releaseId: string | number, payload: PilotPayload = {}) {
  return pilotRequest<any>(`/api/pilot-deploy/releases/${releaseId}/retry`, payload)
}

export function pilotEligibility(releaseId: string | number) {
  return pilotRequest<any>(`/api/pilot-deploy/releases/${releaseId}/eligibility`)
}

export function listPilotNodes() {
  return pilotRequest<{ items: any[] }>('/api/pilot-deploy/nodes')
}

export function resetPilotState() {
  return pilotRequest<{ ok: boolean; message: string }>('/api/pilot-deploy/reset', {})
}

export function confirmGradientActualVersion(payload: PilotPayload) {
  return pilotRequest<any>('/api/gradient_encrypt/confirm-version', payload)
}
