import type { UsageRecord } from './usage'

export interface ReviewPerson {
  role: 'student' | 'teacher' | 'administrator'
  id: string
  account: string
  name: string
}
export interface Rectification {
  id: string
  usage_id: string
  description: string
  assignee: ReviewPerson
  status: 'assigned' | 'pending_review' | 'resolved'
  result: string | null
  created_by: ReviewPerson
  created_at: string
  updated_at: string
  resolved_at: string | null
}
export interface ReviewEvent {
  id: string
  rectification_id: string | null
  action:
    'accept' | 'rectify' | 'assign' | 'result' | 'recheck_pass' | 'recheck_fail'
  actor: ReviewPerson
  recorded_at: string
  details: {
    revision: number
    opinion?: string
    result?: string
    assignee?: ReviewPerson
    previous_assignee?: ReviewPerson
    previous_result?: string | null
    issues?: { description: string; assignee: ReviewPerson }[]
  }
}
export interface UsageReview {
  usage: UsageRecord
  rectifications: Rectification[]
  history: ReviewEvent[]
}
export interface ReviewDetail {
  can_review: boolean
  review: UsageReview
}
export interface ManagedHandover {
  usage: UsageRecord
  resource: {
    id: string
    type: 'equipment' | 'laboratory'
    name: string
    code: string
  }
  can_review: boolean
  open_rectification_count: number
}
export type ReviewStatusFilter =
  '' | 'pending_acceptance' | 'rectification' | 'completed'
export interface ManagedHandovers {
  handovers: ManagedHandover[]
  assignee_options: ReviewPerson[]
}
export interface ReviewInput {
  action: 'accept' | 'rectify' | 'assign' | 'recheck'
  revision: number
  opinion: string
  issues?: {
    description: string
    assignee: Pick<ReviewPerson, 'role' | 'id'>
  }[]
  rectification_id?: string
  assignee?: Pick<ReviewPerson, 'role' | 'id'>
  decision?: 'pass' | 'fail'
}
export interface AssignedRectification {
  rectification: Rectification
  reservation_id: string
  usage_status: UsageRecord['status']
  review_revision: number
  resource_name: string
  history: ReviewEvent[]
}
