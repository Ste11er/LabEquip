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
  recorded_at: string | null
  recorded_by: UsagePerson | null
  participants: UsagePerson[]
  operators: (UsagePerson & {
    equipment_id: string
    equipment_code: string
    equipment_name: string
  })[]
}
