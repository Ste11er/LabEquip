import { handoverRequest } from './handover.ts'
import type {
  AssignedRectification,
  ManagedHandovers,
  ReviewDetail,
  ReviewInput,
  ReviewStatusFilter,
  UsageReview,
} from '../types/acceptance'

export function managedHandovers(
  lab: string,
  status: ReviewStatusFilter,
): Promise<ManagedHandovers> {
  const query = status ? `?${new URLSearchParams({ status })}` : ''
  return handoverRequest(
    `/admin/labs/${encodeURIComponent(lab)}/handovers${query}`,
  )
}
export function usageReview(id: string): Promise<ReviewDetail> {
  return handoverRequest(`/reservations/${encodeURIComponent(id)}/acceptance`)
}
export function saveReview(
  lab: string,
  id: string,
  input: ReviewInput,
): Promise<{ message: string; review: UsageReview }> {
  return handoverRequest(
    `/admin/labs/${encodeURIComponent(lab)}/handovers/${encodeURIComponent(id)}/review`,
    input,
  )
}
export async function assignedRectifications(): Promise<
  AssignedRectification[]
> {
  return (
    await handoverRequest<{ rectifications: AssignedRectification[] }>(
      '/rectifications/me',
    )
  ).rectifications
}
export function submitRectificationResult(
  id: string,
  revision: number,
  result: string,
): Promise<{
  message: string
  rectification: AssignedRectification['rectification']
  review_revision: number
  usage_status: AssignedRectification['usage_status']
}> {
  return handoverRequest(`/rectifications/${encodeURIComponent(id)}/result`, {
    revision,
    result,
  })
}
