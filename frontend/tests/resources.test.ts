import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  bookEquipment,
  listLaboratories,
  resourceDetail,
  searchResources,
} from '../src/api/resources.ts'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})

test('catalog requests all resources with session cookies and no cache', async () => {
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/resources')
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
    assert.equal(init?.body, undefined)
    return Response.json({ resources: [] })
  }
  assert.deepEqual(await searchResources({ laboratoryId: '', name: '  ' }), [])
})

test('combined laboratory/name filters preserve literal Unicode and special characters', async () => {
  globalThis.fetch = async (url) => {
    const request = new URL(String(url), 'http://localhost')
    assert.equal(request.pathname, '/api/resources')
    assert.equal(request.searchParams.get('lab_id'), '3')
    assert.equal(request.searchParams.get('name'), "显微镜 & 50%_O'Brien")
    return Response.json({ resources: [{ code: 'EQ-1' }] })
  }
  const result = await searchResources({
    laboratoryId: '3',
    name: " 显微镜 & 50%_O'Brien ",
  })
  assert.equal(result[0].code, 'EQ-1')
})

test('laboratory options use the catalog route instead of management grants', async () => {
  globalThis.fetch = async (url) => {
    assert.equal(url, '/api/labs')
    return Response.json({ laboratories: [{ id: '2', name: '材料实验室' }] })
  }
  assert.equal((await listLaboratories())[0].name, '材料实验室')
})

test('authentication and database errors remain errors instead of empty results', async () => {
  for (const status of [401, 503]) {
    globalThis.fetch = async () =>
      Response.json({ message: '请重新登录或稍后重试' }, { status })
    await assert.rejects(
      searchResources({ laboratoryId: '', name: '' }),
      /请重新登录或稍后重试/,
    )
  }
})

test('network and non-JSON failures show resource-specific errors', async () => {
  globalThis.fetch = async () => {
    throw new TypeError('fetch failed')
  }
  await assert.rejects(listLaboratories(), /无法连接资源服务/)
  globalThis.fetch = async () =>
    new Response('<html>error</html>', { status: 502 })
  await assert.rejects(listLaboratories(), /无效响应/)
})

test('resource detail keeps type and ID separate and requests the selected date', async () => {
  const calls: unknown[] = []
  globalThis.fetch = async (url, init) => {
    calls.push(url)
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
    return Response.json({ date: '2030-06-01', slots: [] })
  }
  await resourceDetail('equipment', '7', '2030-06-01')
  await resourceDetail('laboratory', '7')
  assert.deepEqual(calls, [
    '/api/resources/equipment/7?date=2030-06-01',
    '/api/resources/laboratory/7',
  ])
})

test('missing detail remains an error rather than an empty schedule', async () => {
  globalThis.fetch = async () =>
    Response.json({ message: '未找到该资源' }, { status: 404 })
  await assert.rejects(resourceDetail('equipment', '99'), /未找到该资源/)
})

test('equipment booking sends only the selected resource/date/range and reads the confirmed receipt', async () => {
  const input = {
    equipment_id: '7',
    date: '2030-06-01',
    start_minute: 540,
    end_minute: 600,
  }
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/reservations/equipment')
    assert.equal(init?.method, 'POST')
    assert.equal(init?.credentials, 'same-origin')
    assert.deepEqual(JSON.parse(String(init?.body)), input)
    return Response.json(
      { reservation: { ...input, id: '42', status: 'confirmed' } },
      { status: 201 },
    )
  }
  assert.equal((await bookEquipment(input)).id, '42')
})

test('booking permission/conflict errors stay visible and uncertain network results are not retried', async () => {
  const input = {
    equipment_id: '7',
    date: '2030-06-01',
    start_minute: 540,
    end_minute: 600,
  }
  for (const status of [403, 409]) {
    globalThis.fetch = async () =>
      Response.json({ message: '准入失效或时段被占用' }, { status })
    await assert.rejects(bookEquipment(input), /准入失效或时段被占用/)
  }
  let calls = 0
  globalThis.fetch = async () => {
    calls++
    throw new TypeError('connection lost')
  }
  await assert.rejects(bookEquipment(input), /结果暂无法确认/)
  assert.equal(calls, 1)
})
