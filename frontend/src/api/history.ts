import { handoverRequest } from './handover.ts'
import type { HistoryFilters, OperatingHistory } from '../types/history'

export function operatingHistory(
  labId: string,
  filters: HistoryFilters,
  offset = 0,
): Promise<OperatingHistory> {
  const query = new URLSearchParams()
  if (filters.equipmentId) query.set('equipment_id', filters.equipmentId)
  if (filters.from) query.set('from', filters.from)
  if (filters.to) query.set('to', filters.to)
  if (offset) query.set('offset', String(offset))
  return handoverRequest(
    `/admin/labs/${encodeURIComponent(labId)}/history${query.size ? `?${query}` : ''}`,
    undefined,
    '运行历史',
  )
}
