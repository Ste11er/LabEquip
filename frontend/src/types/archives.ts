export interface LaboratoryArchive {
  id: string
  code: string
  name: string
  location: string
  purpose: string
  responsible_person: string
}
export interface EquipmentArchive {
  id: string
  laboratory_id: string
  code: string
  name: string
  model: string
  purchased_on: string | null
  accepted_on: string | null
  responsible_person: string
  purpose: string
  qualification_requirement: string
  status: string
}
export type EquipmentImportRow = Omit<
  EquipmentArchive,
  'id' | 'laboratory_id' | 'status'
>
export interface EquipmentImportPreview {
  count: number
  issues: { index: number; message: string }[]
}
export interface AdministratorOption {
  id: string
  name: string
  account: string
}
export type ArchiveSnapshot = Record<string, unknown> | string[] | null
export interface ArchiveHistory {
  id: string
  action: 'laboratory' | 'equipment' | 'managers'
  before_data: ArchiveSnapshot
  after_data: ArchiveSnapshot
  actor_name: string
  recorded_at: string
}
export interface Archives {
  can_assign_managers: boolean
  laboratory: LaboratoryArchive
  equipment: EquipmentArchive[]
  managers: string[]
  administrator_options: AdministratorOption[]
  history: ArchiveHistory[]
}
