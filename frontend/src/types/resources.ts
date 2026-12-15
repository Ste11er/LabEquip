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
  responsible_person?: string | null
  model?: string | null
  purchased_on?: string | null
  accepted_on?: string | null
  laboratory: LaboratoryOption & { status: ResourceStatus }
}
export interface ResourceFilters {
  laboratoryId: string
  name: string
}
export interface ResourceSlot {
  start_minute: number
  end_minute: number
  start_time: string
  end_time: string
  status: 'free' | 'occupied' | 'not_open' | 'disabled'
  selectable: boolean
  reason: string
}
export interface ResourceDetail {
  resource: Resource
  conditions: { laboratory_access: string; equipment_qualification: string }
  date: string
  timezone: 'Asia/Shanghai'
  slots: ResourceSlot[]
}
export interface EquipmentReservationInput {
  equipment_id: string
  date: string
  start_minute: number
  end_minute: number
}
export interface EquipmentReservation extends EquipmentReservationInput {
  id: string
  status: 'confirmed'
}
export interface MyReservation {
  purpose?: string
  participants?: ReservationParticipant[]
  id: string
  date: string
  start_minute: number
  end_minute: number
  start_time: string
  end_time: string
  status: 'confirmed' | 'cancelled'
  can_cancel: boolean
  handover_pending?: boolean
  cancellation_block_reason: string
  resource: {
    type: 'laboratory' | 'equipment'
    id: string
    code: string
    name: string
    location: string
    laboratory: LaboratoryOption
  }
  cancellation: {
    source: 'user' | 'administrator' | 'system' | null
    reason: string
    cancelled_at: string | null
    actor?: import('./acceptance').ReviewPerson
  } | null
}
export interface CancellationNotification {
  reservation_id: string
  resource_name: string
  date: string
  start_time: string
  end_time: string
  reason: string
  source?: 'administrator' | 'system'
  cancelled_at: string | null
}
export interface MyReservationsResult {
  timezone: 'Asia/Shanghai'
  reservations: MyReservation[]
  notifications: CancellationNotification[]
  overtime_notifications: {
    reservation_id: string
    resource_name: string
    scheduled_end: string
    notified_at: string
    usage_ended: boolean
  }[]
}
export interface CancellationResult {
  message: string
  reservation: { id: string; status: 'cancelled' }
}
export interface ReservationParticipantInput {
  role: 'student' | 'teacher'
  account: string
}
export interface ReservationParticipant extends ReservationParticipantInput {
  id: string
  name: string
}
export interface ClassRosterStudent {
  account: string
  name: string | null
  status: 'admitted' | 'unmatched' | 'not_admitted' | 'owner'
  duplicates: number
}
export interface LaboratoryReservationInput {
  laboratory_id: string
  date: string
  start_minute: number
  end_minute: number
  purpose: string
  participants: ReservationParticipantInput[]
}
export interface LaboratoryReservation extends Omit<
  LaboratoryReservationInput,
  'participants'
> {
  id: string
  status: 'confirmed'
  participants: ReservationParticipant[]
}
export interface ManagedReservation extends MyReservation {
  owner: {
    id: string
    role: 'student' | 'teacher'
    account: string
    name: string
  }
}
export interface ResourceDateFilters {
  from: string
  to: string
  equipmentId: string
}
export interface ManagedReservationFilters extends ResourceDateFilters {
  status: '' | 'confirmed' | 'cancelled'
}
