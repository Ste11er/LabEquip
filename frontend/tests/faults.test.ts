import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  createFault,
  changeFaultStatus,
  faultPhotoUrl,
  faultReports,
  loadFault,
  previewFault,
  recordFaultHandling,
  recordFaultRepair,
  reviewFaultRepair,
  uploadFaultPhoto,
  verifyFault,
} from '../src/api/faults.ts'
import { HandoverRequestError } from '../src/api/handover.ts'
import {
  faultInput,
  faultTargetKey,
  faultVerification,
  isFaultReporter,
} from '../src/views/resourceFaults.ts'
import type {
  FaultPreview,
  FaultReport,
  FaultTarget,
} from '../src/types/faults'

const target: FaultTarget = {
  type: 'equipment',
  id: '1',
  name: '示波器',
  code: 'E1',
}
const lab: FaultTarget = {
  type: 'laboratory',
  id: '1',
  name: '物理实验室',
  code: 'A',
}
const fault: FaultReport = {
  id: '12',
  laboratory_id: '1',
  resource: { ...target, status: 'active', laboratory_status: 'active' },
  reservation_id: '31',
  description: '异常振动',
  reporter: { role: 'teacher', id: '1', name: '教师', account: 'teacher' },
  status: 'reported',
  revision: 2,
  reported_at: '2030-06-01 10:00:00',
  verified_by: null,
  verified_at: null,
  verification_opinion: null,
  repair: null,
  attachments: [],
  impacts: [],
  history: [],
}
const preview: FaultPreview = {
  revision: 2,
  resource_status: 'active',
  impact: {
    cancel_reservation_ids: ['41', '42'],
    retain_reservation_ids: ['31'],
    reservations: [],
  },
}
const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})

test('reports distinguish laboratory/equipment IDs, restrict choices and preserve the linked reservation', () => {
  assert.notEqual(faultTargetKey(target), faultTargetKey(lab))
  assert.deepEqual(
    faultInput('equipment:1', [target, lab], ' 异常振动 ', '31'),
    {
      resource_type: 'equipment',
      resource_id: '1',
      reservation_id: '31',
      description: '异常振动',
    },
  )
  assert.deepEqual(faultInput('laboratory:1', [lab], ' 实验室漏水 '), {
    resource_type: 'laboratory',
    resource_id: '1',
    description: '实验室漏水',
  })
  assert.throws(() => faultInput('equipment:2', [target], '故障'), /资源/)
  assert.throws(() => faultInput('equipment:1', [target], ' '), /描述/)
  assert.throws(
    () => faultInput('equipment:1', [target], 'x'.repeat(5001)),
    /描述/,
  )
  assert.throws(
    () => faultInput('equipment:1', [target], '故障', '1x'),
    /预约编号/,
  )
  assert.equal(
    isFaultReporter(fault, {
      role: 'student',
      id: '1',
      name: '学生',
      campus_id: '2024',
    }),
    false,
  )
  assert.equal(
    isFaultReporter(fault, {
      role: 'teacher',
      id: '1',
      name: '教师',
      account: 'teacher',
    }),
    true,
  )
})

test('disable requires the current preview and explicit confirmation, preserves the exact impact lists and resource status', () => {
  assert.throws(
    () => faultVerification(fault, 'disable', '需停用', null, true),
    /预览/,
  )
  assert.throws(
    () =>
      faultVerification(
        fault,
        'disable',
        '需停用',
        { ...preview, revision: 1 },
        true,
      ),
    /预览/,
  )
  assert.throws(
    () => faultVerification(fault, 'disable', '需停用', preview, false),
    /确认/,
  )
  const input = faultVerification(fault, 'disable', ' 设备故障 ', preview, true)
  assert.deepEqual(input, {
    revision: 2,
    decision: 'disable',
    opinion: '设备故障',
    resource_status: 'active',
    cancel_reservation_ids: ['41', '42'],
    retain_reservation_ids: ['31'],
  })
  if (input.decision === 'disable') input.cancel_reservation_ids.push('99')
  assert.deepEqual(preview.impact.cancel_reservation_ids, ['41', '42'])
  assert.deepEqual(
    faultVerification(fault, 'dismiss', ' 核实不成立 ', null, false),
    { revision: 2, decision: 'dismiss', opinion: '核实不成立' },
  )
  assert.throws(
    () =>
      faultVerification(
        { ...fault, status: 'confirmed' },
        'dismiss',
        '说明',
        null,
        false,
      ),
    /已核实/,
  )
  assert.throws(
    () => faultVerification(fault, 'dismiss', ' ', null, false),
    /意见/,
  )
})

test('fault requests keep cookies, encode routes and send revisioned decisions and handling notes without client actors', async () => {
  const calls: { path: string; options: RequestInit }[] = []
  globalThis.fetch = async (path, options) => {
    calls.push({ path: String(path), options: options! })
    return new Response(
      JSON.stringify({ fault, faults: [fault], ...preview }),
      { status: 200 },
    )
  }
  await faultReports('', 'reported')
  await faultReports('A/B', 'dismissed')
  assert.deepEqual(await loadFault('12'), fault)
  await createFault(faultInput('equipment:1', [target], '异常振动', '31'))
  await previewFault('1', '12')
  await verifyFault(
    '1',
    '12',
    faultVerification(fault, 'disable', '停用', preview, true),
  )
  await recordFaultHandling('1', '12', 3, '31', '已联系负责人')
  await uploadFaultPhoto('12', {
    name: '现场.png',
    content_type: 'image/png',
    data_base64: 'AAAA',
  })
  assert.deepEqual(
    calls.map((call) => call.path),
    [
      '/api/faults/me?status=reported',
      '/api/admin/labs/A%2FB/faults?status=dismissed',
      '/api/faults/12',
      '/api/faults',
      '/api/admin/labs/1/faults/12/impact',
      '/api/admin/labs/1/faults/12/verify',
      '/api/admin/labs/1/faults/12/handling',
      '/api/faults/12/attachments',
    ],
  )
  for (const call of calls) {
    assert.equal(call.options.credentials, 'same-origin')
    assert.equal(call.options.cache, 'no-store')
  }
  assert.deepEqual(JSON.parse(String(calls[6]!.options.body)), {
    revision: 3,
    reservation_id: '31',
    note: '已联系负责人',
  })
  assert.equal(faultPhotoUrl('A/B'), '/api/fault-attachments/A%2FB')
})

test('conflicts and uncertain failures remain errors and never automatically resubmit a mutation', async () => {
  let calls = 0
  globalThis.fetch = async () => {
    calls++
    return new Response(JSON.stringify({ message: '受影响预约已变化' }), {
      status: 409,
    })
  }
  await assert.rejects(
    () =>
      verifyFault(
        '1',
        '12',
        faultVerification(fault, 'disable', '停用', preview, true),
      ),
    (error: unknown) =>
      error instanceof HandoverRequestError && error.status === 409,
  )
  assert.equal(calls, 1)
  globalThis.fetch = async () => {
    calls++
    throw new Error('network')
  }
  await assert.rejects(
    () => createFault(faultInput('equipment:1', [target], '故障')),
    /结果暂无法确认/,
  )
  assert.equal(calls, 2)
  await assert.rejects(() => loadFault('12'), /故障信息暂时无法读取/)
})

test('repair reviews send the displayed fault revision and use the server result for restored and blocked resources', async () => {
  const requests: { path: string; body: unknown }[] = []
  const response = {
    ...fault,
    status: 'resolved',
    resource: {
      ...fault.resource,
      status: 'active',
      laboratory_status: 'disabled',
    },
    repair: { status: 'passed' },
  }
  globalThis.fetch = async (path, options) => {
    requests.push({
      path: String(path),
      body: JSON.parse(String(options?.body)),
    })
    return new Response(JSON.stringify({ fault: response }))
  }
  await recordFaultRepair('A/B', '12', 2, {
    responsible_person: '王工',
    result: '已更换接头',
  })
  assert.deepEqual(
    await reviewFaultRepair('A/B', '12', 3, {
      decision: 'pass',
      opinion: '检查通过',
    }),
    response,
  )
  assert.deepEqual(requests, [
    {
      path: '/api/admin/labs/A%2FB/faults/12/repair',
      body: { responsible_person: '王工', result: '已更换接头', revision: 2 },
    },
    {
      path: '/api/admin/labs/A%2FB/faults/12/repair-review',
      body: { decision: 'pass', opinion: '检查通过', revision: 3 },
    },
  ])
})

test('start and archive post the current revision and return the updated fault', async () => {
  for (const [action, status] of [
    ['start', 'processing'],
    ['archive', 'archived'],
  ] as const) {
    globalThis.fetch = async (path, options) => {
      assert.equal(String(path), '/api/admin/labs/1/faults/12/' + action)
      assert.equal(options?.method, 'POST')
      assert.deepEqual(JSON.parse(String(options.body)), { revision: 4 })
      return Response.json({ fault: { ...fault, status, revision: 5 } })
    }
    const updated = await changeFaultStatus('1', '12', 4, action)
    assert.equal(updated.status, status)
    assert.equal(updated.revision, 5)
  }
})
