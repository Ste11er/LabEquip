import assert from 'node:assert/strict'
import { test } from 'node:test'
import { selectSlot } from '../src/views/slotSelection.ts'
import type { ResourceSlot } from '../src/types/resources'

function slot(
  start: number,
  status: ResourceSlot['status'] = 'free',
  future = true,
): ResourceSlot {
  return {
    start_minute: start,
    end_minute: start + 30,
    start_time: '',
    end_time: '',
    status,
    selectable: status === 'free' && future,
    reason: '',
  }
}

test('a single half-hour and a continuous multi-slot range can be selected and cleared', () => {
  const slots = [slot(540), slot(570), slot(600), slot(630)]
  const first = selectSlot(slots, null, 0)
  assert.deepEqual(first, { range: { start: 0, end: 0 }, error: '' })
  assert.equal(selectSlot(slots, first.range, 0).range, null)
  const range = selectSlot(slots, first.range, 2)
  assert.deepEqual(range.range, { start: 0, end: 2 })
  assert.equal(
    slots[range.range!.end].end_minute - slots[range.range!.start].start_minute,
    90,
  )
  assert.deepEqual(selectSlot(slots, range.range, 3).range, {
    start: 3,
    end: 3,
  })
  assert.deepEqual(selectSlot(slots, { start: 3, end: 3 }, 1).range, {
    start: 1,
    end: 3,
  })
})

test('selection cannot cross occupied, unopened, disabled or elapsed slots', () => {
  for (const blocked of [
    slot(570, 'occupied'),
    slot(570, 'not_open'),
    slot(570, 'disabled'),
    slot(570, 'free', false),
  ]) {
    const slots = [slot(540), blocked, slot(600)]
    const anchor = { start: 0, end: 0 }
    const result = selectSlot(slots, anchor, 2)
    assert.deepEqual(result.range, anchor)
    assert.match(result.error, /不能跨过/)
    assert.equal(selectSlot(slots, null, 1).range, null)
    assert.match(selectSlot(slots, null, 1).error, /不可选择/)
  }
})
