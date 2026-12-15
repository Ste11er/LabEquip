import type { Resource } from './resources'

export type UsageResource = Pick<
  Resource,
  'id' | 'code' | 'name' | 'type' | 'status' | 'laboratory'
>

export interface UsagePersonInput {
  role: 'student' | 'teacher'
  id: string
}

export interface UsagePerson extends UsagePersonInput {
  account: string
  name: string
}

export interface UsageOperatorInput extends UsagePersonInput {
  equipment_id: string
}

export interface NextUsageReservation {
  reservation_id: string
  starts_at: string
  recipient: UsagePerson
}

export interface UsageTransfer extends NextUsageReservation {
  sender: UsagePerson
  sent_at: string
  received_at: string | null
}

export interface IncomingHandover {
  reservation_id: string
  resource_name: string
  resource_code: string
  ended_at: string
  sender: UsagePerson
  sent_at: string
  equipment_condition: string
  anomalies: string
  item_handover: string
}

export interface UsageInput {
  started_at: string
  participants: UsagePersonInput[]
  operators: UsageOperatorInput[]
}

export interface UsageRecord {
  id: string
  reservation_id: string
  started_at: string
  status: 'in_progress' | 'pending_acceptance' | 'rectification' | 'completed'
  review_revision: number
  completed_at: string | null
  completed_by: import('./acceptance').ReviewPerson | null
  ended_at: string | null
  submitted_at: string | null
  submitted_by: UsagePerson | null
  end_checks: EndChecks | null
  handover?: UsageTransfer | null
  recorded_at: string | null
  recorded_by: UsagePerson | null
  participants: UsagePerson[]
  operators: (UsagePerson & {
    equipment_id: string
    equipment_code: string
    equipment_name: string
  })[]
  fault_impacts?: {
    fault_id: string
    effect: 'retained'
    handling_note: string
    handled_by: import('./acceptance').ReviewPerson | null
    handled_at: string | null
  }[]
}

export interface CheckItem {
  id: string
  label: string
  kind: 'text' | 'boolean'
  required: boolean
  photo_required: boolean
}

export interface UsageChecklist {
  revision: number
  items: CheckItem[]
}

export interface CheckAnswer {
  id: string
  value: string | boolean | null
  attachment_ids: string[]
}

export interface EndChecks {
  checklist_revision: number
  equipment_condition: string
  environment_restoration: string
  anomalies: string
  item_handover: string
  attachment_ids: string[]
  checks: (CheckItem & CheckAnswer)[]
}

export interface HandoverInput extends Omit<EndChecks, 'checks'> {
  ended_at: string
  checks: CheckAnswer[]
  next_reservation_id?: string
  next_starts_at?: string
}

export interface UsageAttachment {
  id: string
  name: string
  content_type: 'image/png' | 'image/jpeg'
  size: number
  uploaded_by: UsagePerson
  uploaded_at: string
}

export interface HandoverOverview {
  usage: UsageRecord
  checklist: UsageChecklist
  attachments: UsageAttachment[]
  next_reservation: NextUsageReservation | null
}

export interface EquipmentCheckOverview {
  id: string
  code: string
  name: string
  status: 'active' | 'disabled'
  laboratory_status: 'active' | 'disabled'
  checks: {
    reservation_id: string
    booking_date: string
    owner_name: string
    started_at: string
    ended_at: string | null
    submitted_at: string | null
    progress:
      | 'in_use'
      | 'unsubmitted'
      | 'waiting_for_handover'
      | 'submitted'
      | 'accepted'
    review_status: UsageRecord['status']
  }[]
}

export interface PhotoInput {
  name: string
  content_type: UsageAttachment['content_type']
  data_base64: string
}
