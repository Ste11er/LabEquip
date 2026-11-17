import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  HandoverRequestError,
  loadChecklist,
  loadHandover,
  saveChecklist,
  submitHandover,
  uploadUsagePhoto,
  usagePhotoUrl,
} from '../src/api/handover.ts'
import {
  blankAnswers,
  checklistInput,
  handoverInput,
  usageStatusLabels,
  validatePhoto,
} from '../src/views/usageHandover.ts'
import type {
  UsageAttachment,
  UsageChecklist,
  UsageRecord,
} from '../src/types/usage'

const now = Date.parse('2030-06-02T10:30:00+08:00')
const owner = {
  role: 'student' as const,
  id: '1',
  name: '学生甲',
  account: '20240001',
}
const usage: UsageRecord = {
  id: '10',
  reservation_id: '42',
  started_at: '2030-06-01 09:00:00',
  status: 'in_progress',
  review_revision: 0,
  completed_at: null,
  completed_by: null,
  ended_at: null,
  submitted_at: null,
  submitted_by: null,
  end_checks: null,
  recorded_at: null,
  recorded_by: owner,
  participants: [owner],
  operators: [],
}
const config: UsageChecklist = {
  revision: 2,
  items: [
    {
      id: 'run',
      label: '持续运行状态',
      kind: 'boolean',
      required: true,
      photo_required: true,
    },
    {
      id: 'keys',
      label: '物品交接',
      kind: 'text',
      required: false,
      photo_required: false,
    },
  ],
}
const form = {
  endedAt: '2030-06-02T10:00',
  equipmentCondition: ' 正常运行 ',
  environmentRestoration: '已清理',
  anomalies: '无',
  itemHandover: '',
}
const photo: UsageAttachment = {
  id: '7',
  name: '检查.png',
  content_type: 'image/png',
  size: 120,
  uploaded_by: owner,
  uploaded_at: '2030-06-02 10:00:00',
}
const answers = [{ id: 'run', value: false, attachment_ids: ['7'] }]
const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})

test('handover accepts actual overtime and false answers, strips client labels and leaves optional answers null', () => {
  const result = handoverInput(
    usage,
    config,
    form,
    answers,
    ['7', '7'],
    [photo],
    now,
  )
  assert.equal(result.ended_at, '2030-06-02 10:00:00')
  assert.equal(result.equipment_condition, '正常运行')
  assert.deepEqual(result.checks, [
    { id: 'run', value: false, attachment_ids: ['7'] },
    { id: 'keys', value: null, attachment_ids: [] },
  ])
  assert.deepEqual(result.attachment_ids, ['7'])
  assert.equal(result.checklist_revision, 2)
  assert.equal(usageStatusLabels.pending_acceptance, '待验收')
})

test('handover rejects unfinished required answers, missing/unselected/foreign photos, bad times and submitted usage', () => {
  for (const input of [
    [],
    [{ id: 'run', value: null, attachment_ids: ['7'] }],
  ]) {
    assert.throws(
      () => handoverInput(usage, config, form, input, ['7'], [photo], now),
      /请完成/,
    )
  }
  assert.throws(
    () =>
      handoverInput(
        usage,
        config,
        form,
        [{ id: 'run', value: false, attachment_ids: [] }],
        [],
        [photo],
        now,
      ),
    /关联照片/,
  )
  assert.throws(
    () => handoverInput(usage, config, form, answers, [], [photo], now),
    /选入本次提交/,
  )
  assert.throws(
    () => handoverInput(usage, config, form, answers, ['7'], [], now),
    /照片列表/,
  )
  for (const endedAt of [
    'invalid',
    '2030-06-01T08:59:00',
    '2030-06-02T10:31:00',
  ]) {
    assert.throws(
      () =>
        handoverInput(
          usage,
          config,
          { ...form, endedAt },
          answers,
          ['7'],
          [photo],
          now,
        ),
      /实际结束时间/,
    )
  }
  assert.throws(
    () =>
      handoverInput(
        { ...usage, status: 'pending_acceptance' },
        config,
        form,
        answers,
        ['7'],
        [photo],
        now,
      ),
    /已提交/,
  )
  assert.throws(
    () =>
      handoverInput(
        usage,
        config,
        { ...form, anomalies: ' ' },
        answers,
        ['7'],
        [photo],
        now,
      ),
    /异常说明/,
  )
  assert.throws(
    () =>
      handoverInput(
        usage,
        config,
        form,
        [{ ...answers[0], value: 'false' }],
        ['7'],
        [photo],
        now,
      ),
    /回答/,
  )
})

test('empty configuration uses standard checks; refreshed configurations start with unanswered items', () => {
  const empty = { revision: 0, items: [] }
  assert.deepEqual(
    handoverInput(usage, empty, form, [], [], [], now).checks,
    [],
  )
  assert.deepEqual(blankAnswers(config), [
    { id: 'run', value: null, attachment_ids: [] },
    { id: 'keys', value: null, attachment_ids: [] },
  ])
  const changed = {
    revision: 3,
    items: [{ ...config.items[0], label: '新要求' }],
  }
  assert.equal(blankAnswers(changed)[0].value, null)
  assert.deepEqual(
    checklistInput({
      ...changed,
      items: [{ ...changed.items[0], label: ' 新要求 ' }],
    }),
    changed,
  )
  assert.throws(
    () =>
      checklistInput({ ...config, items: [config.items[0], config.items[0]] }),
    /唯一/,
  )
  assert.throws(
    () =>
      checklistInput({ ...config, items: [{ ...config.items[0], label: '' }] }),
    /名称/,
  )
})

test('photo selection validates the supported formats and limit before upload', () => {
  validatePhoto({
    name: 'photo.jpg',
    type: 'image/jpeg',
    size: 5 * 1024 * 1024,
  })
  for (const file of [
    { name: 'file.pdf', type: 'application/pdf', size: 12 },
    { name: 'photo.png', type: 'image/png', size: 0 },
    { name: 'photo.png', type: 'image/png', size: 5 * 1024 * 1024 + 1 },
  ]) {
    assert.throws(() => validatePhoto(file), /5 MiB/)
  }
})

test('configuration, receipt and photo requests use authenticated uncached routes and the current revision', async () => {
  const calls: [unknown, RequestInit | undefined][] = []
  globalThis.fetch = async (url, init) => {
    calls.push([url, init])
    return Response.json({ checklist: config, usage, attachment: photo })
  }
  assert.deepEqual(await loadChecklist('2'), config)
  await saveChecklist('2', config)
  await loadHandover('42')
  const input = handoverInput(usage, config, form, answers, ['7'], [photo], now)
  await submitHandover('42', input)
  await uploadUsagePhoto('42', {
    name: photo.name,
    content_type: photo.content_type,
    data_base64: 'aGVsbG8=',
  })
  assert.deepEqual(
    calls.map(([url]) => url),
    [
      '/api/admin/labs/2/usage-checklist',
      '/api/admin/labs/2/usage-checklist',
      '/api/reservations/42/handover',
      '/api/reservations/42/handover',
      '/api/reservations/42/handover/attachments',
    ],
  )
  assert.deepEqual(JSON.parse(String(calls[1][1]?.body)), config)
  assert.deepEqual(JSON.parse(String(calls[3][1]?.body)), input)
  for (const [, init] of calls) {
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
  }
  assert.equal(usagePhotoUrl('7'), '/api/usage-attachments/7')
})

test('handover errors preserve status for conflict handling and uncertain writes are never retried', async () => {
  for (const status of [400, 401, 403, 404, 409, 503]) {
    globalThis.fetch = async () =>
      Response.json({ message: `失败 ${status}` }, { status })
    await assert.rejects(
      saveChecklist('2', config),
      (error) =>
        error instanceof HandoverRequestError &&
        error.status === status &&
        error.message === `失败 ${status}`,
    )
  }
  let calls = 0
  globalThis.fetch = async () => {
    calls++
    throw new TypeError('offline')
  }
  await assert.rejects(
    submitHandover(
      '42',
      handoverInput(usage, config, form, answers, ['7'], [photo], now),
    ),
    /读取原记录/,
  )
  assert.equal(calls, 1)
  globalThis.fetch = async () => new Response('invalid')
  await assert.rejects(saveChecklist('2', config), /读取原记录/)
})
