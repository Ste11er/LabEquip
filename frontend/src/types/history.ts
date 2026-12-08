import type { ReviewEvent, ReviewPerson } from './acceptance'
import type { ArchiveHistory, ArchiveSnapshot } from './archives'
import type { FaultReport, FaultTarget } from './faults'
import type { MyReservation } from './resources'
import type { UsageRecord } from './usage'

type ReservationCancellation = NonNullable<MyReservation['cancellation']>

export interface HistoryFilters {
  equipmentId: string
  from: string
  to: string
}

interface HistoryEntry {
  id: string
  occurred_at: string
  resource: FaultTarget
  actor: ReviewPerson | null
  reservation_id: string | null
  usage_id: string | null
  rectification_id: string | null
  fault_id: string | null
}

type HistoryRecord =
  | {
      kind: 'archive'
      action: ArchiveHistory['action']
      details: { before: ArchiveSnapshot; after: ArchiveSnapshot }
    }
  | {
      kind: 'reservation'
      action: 'scheduled'
      details: Pick<MyReservation, 'status' | 'purpose' | 'participants'> & {
        booking_date: string
        start_minute: number
        end_minute: number
        cancellation_source: ReservationCancellation['source']
        cancellation_reason: string
      }
    }
  | {
      kind: 'reservation'
      action: 'cancelled'
      details: Pick<ReservationCancellation, 'source' | 'reason'>
    }
  | {
      kind: 'usage'
      action: 'started'
      details: Pick<UsageRecord, 'recorded_at' | 'participants' | 'operators'>
    }
  | {
      kind: 'handover'
      action: 'submitted'
      details: Pick<UsageRecord, 'ended_at' | 'end_checks'>
    }
  | {
      kind: 'acceptance' | 'rectification'
      action: ReviewEvent['action']
      details: ReviewEvent['details'] & {
        description?: string
        handover_completed?: boolean
      }
    }
  | {
      kind: 'fault' | 'repair'
      action: FaultReport['history'][number]['action']
      details: FaultReport['history'][number]['details']
    }

export type HistoryEvent = HistoryEntry & HistoryRecord

export interface OperatingHistory {
  timezone: 'Asia/Shanghai'
  events: HistoryEvent[]
  next_offset: number | null
}
