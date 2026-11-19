import type {
  HandoverInput,
  HandoverOverview,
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
): Promise<{ message: string; usage: UsageRecord }> {
  return handoverRequest(
    `/reservations/${encodeURIComponent(id)}/handover`,
    input,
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
