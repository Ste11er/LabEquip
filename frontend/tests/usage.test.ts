import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { registerUsage, reservationUsage } from '../src/api/resources.ts'
import {
  personKey,
  shanghaiDateTime,
  usageBlockReason,
  usageInput,
} from '../src/views/usageRegistration.ts'
import type { MyReservation, Resource } from '../src/types/resources'
import type { UsagePerson } from '../src/types/usage'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})
const now = Date.parse('2030-06-01T09:15:00+08:00')
const lab = {
  id: '2',
  code: 'LAB-2',
  name: '物理实验室',
  status: 'active' as const,
}
const booking: MyReservation = {
  id: '42',
  date: '2030-06-01',
  start_minute: 540,
  end_minute: 600,
  start_time: '09:00',
  end_time: '10:00',
  status: 'confirmed',
  can_cancel: false,
  cancellation_block_reason: '已到预约开始时间',
  cancellation: null,
  resource: {
    type: 'equipment',
    id: '3',
    code: 'EQ-3',
    name: '示波器',
    location: '',
    laboratory: lab,
  },
}
const device: Resource = {
  ...booking.resource,
  type: 'equipment',
  purpose: '',
  status: 'active',
  laboratory: lab,
}
const owner: UsagePerson = {
  role: 'student',
  id: '1',
  account: '20240001',
  name: '学生甲',
}
const teacher: UsagePerson = {
  role: 'teacher',
  id: '1',
  account: 'teacher01',
  name: '教师甲',
}

test('usage time follows Shanghai time regardless of the browser timezone and excludes the ending boundary', () => {
  assert.equal(shanghaiDateTime(now), '2030-06-01T09:15:00')
  assert.equal(usageBlockReason(booking, [device], now), '')
  assert.match(usageBlockReason(booking, [device], now - 3600000), /尚未开始/)
  assert.match(
    usageBlockReason(
      booking,
      [device],
      Date.parse('2030-06-01T10:00:00+08:00'),
    ),
    /已结束/,
  )
  assert.match(
    usageBlockReason({ ...booking, status: 'cancelled' }, [device], now),
    /已取消/,
  )
  assert.equal(
    usageBlockReason({ ...booking, end_time: '24:00' }, [device], now),
    '',
  )
})

test('usage blocks a closed lab or disabled scoped equipment while unrelated equipment stays independent', () => {
  const stopped = { ...device, id: '4', status: 'disabled' as const }
  assert.equal(usageBlockReason(booking, [device, stopped], now), '')
  assert.match(
    usageBlockReason(
      booking,
      [{ ...device, laboratory: { ...lab, status: 'disabled' } }],
      now,
    ),
    /已关闭/,
  )
  const room = {
    ...booking,
    resource: { ...booking.resource, type: 'laboratory' as const, id: lab.id },
  }
  assert.match(usageBlockReason(room, [device, stopped], now), /停用设备/)
  assert.match(usageBlockReason(booking, [], now), /无法读取/)
})

test('usage payload preserves typed identities and sends canonical input fields only', () => {
  assert.notEqual(personKey(owner), personKey(teacher))
  const operator = { equipmentId: device.id, personKey: personKey(teacher) }
  const input = usageInput(
    booking,
    '2030-06-01T09:05',
    [owner, teacher],
    [operator, operator],
    [device],
    now,
  )
  assert.deepEqual(input, {
    started_at: '2030-06-01 09:05:00',
    participants: [
      { role: 'student', id: '1' },
      { role: 'teacher', id: '1' },
    ],
    operators: [{ equipment_id: device.id, role: 'teacher', id: '1' }],
  })
})

test('usage rejects invalid actual times and operators who are absent or outside the reservation scope', () => {
  for (const time of [
    'invalid',
    '2030-06-01T08:59:00',
    '2030-06-01T09:16:00',
    '2030-06-01T10:00:00',
  ]) {
    assert.throws(
      () => usageInput(booking, time, [owner], [], [device], now),
      /实际开始时间/,
    )
  }
  for (const choice of [
    { equipmentId: '99', personKey: personKey(owner) },
    { equipmentId: device.id, personKey: personKey(teacher) },
  ]) {
    assert.throws(
      () =>
        usageInput(
          booking,
          '2030-06-01T09:05:00',
          [owner],
          [choice],
          [device],
          now,
        ),
      /已到场的实际操作者/,
    )
  }
})

test('usage requests send session credentials and load the saved receipt without changing the owner', async () => {
  const calls: [unknown, RequestInit | undefined][] = []
  globalThis.fetch = async (url, init) => {
    calls.push([url, init])
    return Response.json({ usage: null, resources: [device] })
  }
  assert.deepEqual(await reservationUsage('42'), {
    usage: null,
    resources: [device],
  })
  const input = {
    started_at: '2030-06-01 09:05:00',
    participants: [],
    operators: [],
    confirmed: true as const,
  }
  await registerUsage('42', input)
  assert.equal(calls[0][0], '/api/reservations/42/usage')
  assert.equal(calls[0][1]?.method, 'GET')
  assert.equal(calls[1][1]?.method, 'POST')
  assert.deepEqual(JSON.parse(String(calls[1][1]?.body)), input)
  for (const [, init] of calls) {
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
  }
})

test('usage exposes permission and reservation errors and does not retry uncertain submissions', async () => {
  const input = {
    started_at: '2030-06-01 09:05:00',
    participants: [],
    operators: [],
    confirmed: true as const,
  }
  for (const status of [400, 401, 403, 404, 409, 503]) {
    globalThis.fetch = async () =>
      Response.json({ message: `登记错误 ${status}` }, { status })
    await assert.rejects(
      registerUsage('42', input),
      new RegExp(`登记错误 ${status}`),
    )
  }
  let calls = 0
  globalThis.fetch = async () => {
    calls++
    throw new TypeError('offline')
  }
  await assert.rejects(registerUsage('42', input), /读取登记记录/)
  assert.equal(calls, 1)
  globalThis.fetch = async () => new Response('bad gateway')
  await assert.rejects(registerUsage('42', input), /登记响应无效/)
})
