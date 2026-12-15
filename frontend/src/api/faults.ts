import { handoverRequest } from './handover.ts'
import type {
  FaultInput,
  FaultPreview,
  FaultReport,
  FaultStatus,
  FaultVerification,
  RepairInput,
  RepairReviewInput,
} from '../types/faults'
import type { PhotoInput } from '../types/usage'

export async function faultReports(
  lab = '',
  status: FaultStatus | '' = '',
): Promise<FaultReport[]> {
  const path = lab
    ? `/admin/labs/${encodeURIComponent(lab)}/faults`
    : '/faults/me'
  const query = status ? `?${new URLSearchParams({ status })}` : ''
  return (
    await handoverRequest<{ faults: FaultReport[] }>(
      path + query,
      undefined,
      '故障',
    )
  ).faults
}
export async function loadFault(id: string): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/faults/${encodeURIComponent(id)}`,
      undefined,
      '故障',
    )
  ).fault
}
export async function createFault(input: FaultInput): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>('/faults', input, '故障')
  ).fault
}
export async function uploadFaultPhoto(
  id: string,
  input: PhotoInput,
): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/faults/${encodeURIComponent(id)}/attachments`,
      input,
      '故障',
    )
  ).fault
}
export function faultPhotoUrl(id: string): string {
  return `/api/fault-attachments/${encodeURIComponent(id)}`
}
export function previewFault(lab: string, id: string): Promise<FaultPreview> {
  return handoverRequest(
    `/admin/labs/${encodeURIComponent(lab)}/faults/${encodeURIComponent(id)}/impact`,
    undefined,
    '故障',
  )
}
export async function verifyFault(
  lab: string,
  id: string,
  input: FaultVerification,
): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/admin/labs/${encodeURIComponent(lab)}/faults/${encodeURIComponent(id)}/verify`,
      input,
      '故障',
    )
  ).fault
}
export async function recordFaultHandling(
  lab: string,
  id: string,
  revision: number,
  reservation: string,
  note: string,
): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/admin/labs/${encodeURIComponent(lab)}/faults/${encodeURIComponent(id)}/handling`,
      { revision, reservation_id: reservation, note },
      '故障',
    )
  ).fault
}

export async function changeFaultStatus(
  lab: string,
  id: string,
  revision: number,
  action: 'start' | 'archive',
): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/admin/labs/${encodeURIComponent(lab)}/faults/${encodeURIComponent(id)}/${action}`,
      { revision },
      '故障',
    )
  ).fault
}

export async function recordFaultRepair(
  lab: string,
  id: string,
  revision: number,
  input: RepairInput,
): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/admin/labs/${encodeURIComponent(lab)}/faults/${encodeURIComponent(id)}/repair`,
      { ...input, revision },
      '维修',
    )
  ).fault
}

export async function reviewFaultRepair(
  lab: string,
  id: string,
  revision: number,
  input: RepairReviewInput,
): Promise<FaultReport> {
  return (
    await handoverRequest<{ fault: FaultReport }>(
      `/admin/labs/${encodeURIComponent(lab)}/faults/${encodeURIComponent(id)}/repair-review`,
      { ...input, revision },
      '维修复查',
    )
  ).fault
}
