import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { operatingHistory } from '../src/api/history.ts'
import { HandoverRequestError } from '../src/api/handover.ts'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})

test('history keeps resource and date parameters when reading the next page', async () => {
  const paths: string[] = []
  globalThis.fetch = async (url, init) => {
    paths.push(String(url))
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
    return Response.json({
      events: [],
      next_offset: 50,
      timezone: 'Asia/Shanghai',
    })
  }
  const filters = { equipmentId: '14', from: '2026-11-04', to: '' }
  const page = await operatingHistory('2', filters)
  await operatingHistory('2', filters, page.next_offset ?? 0)
  await operatingHistory('3', { equipmentId: '', from: '', to: '' })
  assert.deepEqual(paths, [
    '/api/admin/labs/2/history?equipment_id=14&from=2026-11-04',
    '/api/admin/labs/2/history?equipment_id=14&from=2026-11-04&offset=50',
    '/api/admin/labs/3/history',
  ])
})

test('history preserves authorization errors so the page can clear old records', async () => {
  globalThis.fetch = async () =>
    Response.json({ message: '无该实验室管理权限。' }, { status: 403 })
  await assert.rejects(
    operatingHistory('2', { equipmentId: '', from: '', to: '' }),
    (error) => error instanceof HandoverRequestError && error.status === 403,
  )
})
