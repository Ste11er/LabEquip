export interface LaboratoryOption {
  id: string
  code: string
  name: string
}

export type ResourceStatus = 'active' | 'disabled'

export interface Resource {
  type: 'laboratory' | 'equipment'
  id: string
  code: string
  name: string
  location: string
  purpose: string
  status: ResourceStatus
  laboratory: LaboratoryOption & { status: ResourceStatus }
}

export interface ResourceFilters {
  laboratoryId: string
  name: string
}
