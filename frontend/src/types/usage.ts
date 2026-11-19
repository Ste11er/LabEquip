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
}

export interface PhotoInput {
  name: string
  content_type: UsageAttachment['content_type']
  data_base64: string
}
