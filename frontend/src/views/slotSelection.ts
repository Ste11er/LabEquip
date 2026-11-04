import type { ResourceSlot } from '../types/resources'

export interface SlotRange {
  start: number
  end: number
}

export function selectSlot(
  slots: ResourceSlot[],
  current: SlotRange | null,
  index: number,
): { range: SlotRange | null; error: string } {
  if (!slots[index]?.selectable)
    return { range: current, error: '该时段不可选择，请选择未来的空闲时段。' }
  if (!current || current.start !== current.end)
    return { range: { start: index, end: index }, error: '' }
  if (current.start === index) return { range: null, error: '' }
  const start = Math.min(current.start, index)
  const end = Math.max(current.start, index)
  if (slots.slice(start, end + 1).some((slot) => !slot.selectable))
    return { range: current, error: '请选择连续空闲时段，不能跨过不可选时段。' }
  return { range: { start, end }, error: '' }
}
