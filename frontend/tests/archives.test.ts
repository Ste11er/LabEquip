import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { loadArchives, saveArchive } from '../src/api/archives.ts'
const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})
test('archive requests retain session, route scope and editable payload', async () => {
  const calls: [unknown, RequestInit | undefined][] = []
  globalThis.fetch = async (url, init) => {
    calls.push([url, init])
    return Response.json({ message: '档案已保存。' })
  }
  await loadArchives('42')
  await saveArchive('42', 'equipment', { code: 'EQ-01', name: '示波器' })
  assert.equal(calls[0][0], '/api/admin/labs/42/archives')
  assert.equal(calls[0][1]?.method, 'GET')
  assert.equal(calls[1][0], '/api/admin/labs/42/archives/equipment')
  assert.equal(calls[1][1]?.method, 'POST')
  assert.deepEqual(JSON.parse(String(calls[1][1]?.body)), {
    code: 'EQ-01',
    name: '示波器',
  })
  for (const [, init] of calls) {
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
  }
})
test('archive API surfaces permission, validation and uniqueness errors', async () => {
  for (const status of [400, 401, 403, 404, 409, 503]) {
    globalThis.fetch = async () =>
      Response.json({ message: `档案错误 ${status}` }, { status })
    await assert.rejects(
      saveArchive('1', 'laboratory', {}),
      new RegExp(`档案错误 ${status}`),
    )
  }
})
test('uncertain save outcomes prompt refresh and never retry automatically', async () => {
  let calls = 0
  globalThis.fetch = async () => {
    calls++
    throw new TypeError('offline')
  }
  await assert.rejects(
    saveArchive('1', 'managers', { ids: [] }),
    /刷新档案后检查/,
  )
  assert.equal(calls, 1)
  await assert.rejects(loadArchives('1'), /档案服务暂不可用/)
})
test('invalid response does not report a successful save', async () => {
  globalThis.fetch = async () => new Response('gateway failed')
  await assert.rejects(saveArchive('1', 'equipment', {}), /响应无效/)
})

test('condition endpoints preserve target, role namespace and affected reservations', async () => {
  const { loadConditions, saveConditions } =
    await import('../src/api/archives.ts')
  const calls: [unknown, RequestInit | undefined][] = []
  globalThis.fetch = async (url, init) => {
    calls.push([url, init])
    return Response.json({
      message: '使用条件已保存。',
      cancelled_reservation_ids: ['31'],
    })
  }
  await loadConditions('9')
  const body = {
    type: 'qualification',
    equipment_id: '5',
    person: { role: 'student', id: '1' },
    grant: false,
  }
  const receipt = await saveConditions('9', 'permission', body)
  assert.equal(calls[0][0], '/api/admin/labs/9/conditions')
  assert.equal(calls[1][0], '/api/admin/labs/9/conditions/permission')
  assert.deepEqual(JSON.parse(String(calls[1][1]?.body)), body)
  assert.deepEqual(receipt.cancelled_reservation_ids, ['31'])
})
