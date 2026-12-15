import type { ResourceDateFilters } from '../types/resources'
import type {
  HandoverInput,
  HandoverOverview,
  EquipmentCheckOverview,
  IncomingHandover,
  NextUsageReservation,
  PhotoInput,
  UsageAttachment,
  UsageChecklist,
  UsageRecord,
} from '../types/usage'

export class HandoverRequestError extends Error {
  status: number | undefined
  constructor(message: string, status?: number) {
    super(message)
    this.status = status
  }
}

export async function handoverRequest<T>(
  path: string,
  body?: object,
  subject = '交接',
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(15_000),
    })
  } catch {
    throw new HandoverRequestError(
      body === undefined
        ? `${subject}信息暂时无法读取，请重试。`
        : '操作结果暂无法确认，请读取原记录后再操作。',
    )
  }
  let data
  try {
    data = await response.json()
  } catch {
    throw new HandoverRequestError('服务响应无效，请读取原记录确认结果。')
  }
  if (!response.ok)
    throw new HandoverRequestError(
      data.message || `${subject}操作失败。`,
      response.status,
    )
  return data
}

export async function loadChecklist(labId: string): Promise<UsageChecklist> {
  return (
    await handoverRequest<{ checklist: UsageChecklist }>(
      `/admin/labs/${encodeURIComponent(labId)}/usage-checklist`,
    )
  ).checklist
}
export function saveChecklist(
  labId: string,
  checklist: UsageChecklist,
): Promise<{ message: string; checklist: UsageChecklist }> {
  return handoverRequest(
    `/admin/labs/${encodeURIComponent(labId)}/usage-checklist`,
    checklist,
  )
}
export function loadHandover(id: string): Promise<HandoverOverview> {
  return handoverRequest(`/reservations/${encodeURIComponent(id)}/handover`)
}
export function submitHandover(
  id: string,
  input: HandoverInput,
): Promise<{
  message: string
  usage: UsageRecord
  next_reservation: NextUsageReservation | null
}> {
  return handoverRequest(
    `/reservations/${encodeURIComponent(id)}/handover`,
    input,
  )
}
export function recordUsageEnd(id: string, endedAt: string) {
  return handoverRequest<{
    message: string
    usage: UsageRecord
    next_reservation: NextUsageReservation | null
  }>(`/reservations/${encodeURIComponent(id)}/handover/end`, {
    ended_at: endedAt,
  })
}
export function refreshTransfer(id: string) {
  return handoverRequest<{
    message: string
    usage: UsageRecord
    next_reservation: NextUsageReservation | null
  }>(`/reservations/${encodeURIComponent(id)}/handover/refresh-transfer`, {})
}
export function loadIncomingHandovers(id: string) {
  return handoverRequest<{ incoming: IncomingHandover[] }>(
    `/reservations/${encodeURIComponent(id)}/handover/incoming`,
  )
}
export function confirmIncomingHandover(id: string, sourceId: string) {
  return handoverRequest<{ message: string }>(
    `/reservations/${encodeURIComponent(id)}/handover/incoming`,
    { source_reservation_id: sourceId },
  )
}
export function loadEquipmentChecks(
  labId: string,
  filters: ResourceDateFilters,
) {
  const query = new URLSearchParams()
  if (filters.from) query.set('from', filters.from)
  if (filters.to) query.set('to', filters.to)
  if (filters.equipmentId) query.set('equipment_id', filters.equipmentId)
  return handoverRequest<{ equipment: EquipmentCheckOverview[] }>(
    `/admin/labs/${encodeURIComponent(labId)}/equipment-checks${query.size ? `?${query}` : ''}`,
    undefined,
    '设备检查总览',
  )
}
export async function uploadUsagePhoto(
  id: string,
  photo: PhotoInput,
): Promise<UsageAttachment> {
  return (
    await handoverRequest<{ attachment: UsageAttachment }>(
      `/reservations/${encodeURIComponent(id)}/handover/attachments`,
      photo,
    )
  ).attachment
}
export function usagePhotoUrl(id: string): string {
  return `/api/usage-attachments/${encodeURIComponent(id)}`
}
