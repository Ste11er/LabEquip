import type { ReviewPerson } from './acceptance'
import type { ResourceStatus } from './resources'
import type { UsageRecord } from './usage'

export interface FaultTarget {
  type: 'laboratory' | 'equipment'
  id: string
  code: string
  name: string
}
export type FaultStatus = 'reported' | 'dismissed' | 'confirmed'
export interface FaultImpact {
  reservation_id: string
  usage_id: string | null
  effect: 'cancelled' | 'retained'
  handling_note: string
  handled_by: ReviewPerson | null
  handled_at: string | null
}
export interface FaultReport {
  id: string
  laboratory_id: string
  resource: FaultTarget & {
    status: ResourceStatus
    laboratory_status: ResourceStatus
  }
  reservation_id: string | null
  description: string
  reporter: ReviewPerson
  status: FaultStatus
  revision: number
  reported_at: string
  verified_by: ReviewPerson | null
  verified_at: string | null
  verification_opinion: string | null
  attachments: {
    id: string
    name: string
    content_type: 'image/png' | 'image/jpeg'
    size: number
    uploaded_at: string
  }[]
  impacts: FaultImpact[]
  history: {
    id: string
    action:
      | 'report'
      | 'attachment'
      | 'dismiss'
      | 'disable'
      | 'handling'
      | 'repair'
      | 'repair_review'
    reservation_id: string | null
    actor: ReviewPerson
    recorded_at: string
    details: {
      description?: string
      opinion?: string
      note?: string
      attachment_id?: string
      previous_status?: ResourceStatus
      cancel_reservation_ids?: string[]
      retain_reservation_ids?: string[]
      responsible_person?: string
      result?: string
      decision?: 'pass' | 'fail'
      resource_restored?: boolean
    }
  }[]
}
export interface FaultPreview {
  revision: number
  resource_status: ResourceStatus
  impact: {
    cancel_reservation_ids: string[]
    retain_reservation_ids: string[]
    reservations: {
      id: string
      date: string
      start_minute: number
      end_minute: number
      resource_name: string
      effect: 'cancel' | 'retain'
      usage_id: string | null
      usage_status: UsageRecord['status'] | null
      owner: ReviewPerson
    }[]
  }
}
export interface FaultInput {
  resource_type: FaultTarget['type']
  resource_id: string
  reservation_id?: string
  description: string
}
export type FaultVerification = {
  revision: number
  opinion: string
} & (
  | { decision: 'dismiss' }
  | {
      decision: 'disable'
      resource_status: ResourceStatus
      cancel_reservation_ids: string[]
      retain_reservation_ids: string[]
    }
)
