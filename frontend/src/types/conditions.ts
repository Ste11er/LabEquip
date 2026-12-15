export interface ConditionEquipment {
  id: string
  code: string
  name: string
  category_id: string | null
  qualification_requirement: string
}
export interface ResourcePerson {
  id: string
  name: string
  account: string
  role: 'student' | 'teacher'
}
export interface ResourcePermission {
  type: 'admission' | 'qualification'
  equipment_id: string | null
  category_id: string | null
  laboratory_id: string
  role: ResourcePerson['role']
  person_id: string
}
export interface CategoryScope {
  category_id: string
  laboratory_id: string
  code: string
  name: string
  device_count: number
}
export interface ResourceOpening {
  resource_type: 'laboratory' | 'equipment'
  resource_id: string
  opening_date: string
  start_minute: number
  end_minute: number
}
export interface ResourceConditions {
  access_requirement: string
  equipment: ConditionEquipment[]
  categories: { id: string; code: string; name: string }[]
  category_scopes: CategoryScope[]
  people: ResourcePerson[]
  openings: ResourceOpening[]
  permissions: ResourcePermission[]
}
export interface OpeningPeriod {
  start_minute: number
  end_minute: number
}

export interface OpeningConfirmation {
  date: string
  previous: string
  proposed: string
  removed: OpeningPeriod[]
  impacts: {
    id: string
    code: string
    name: string
    removed: OpeningPeriod[]
    remaining: OpeningPeriod[]
  }[]
}
