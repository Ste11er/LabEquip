import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  managedHandovers,
  usageReview,
  saveReview,
  assignedRectifications,
  submitRectificationResult,
} from '../src/api/acceptance.ts'
import {
  acceptanceInput,
  canAccept,
  rectificationInput,
  rectificationResult,
  reviewBlockReason,
  reviewPersonKey,
} from '../src/views/usageAcceptance.ts'
import type {
  ReviewDetail,
  ReviewPerson,
  Rectification,
} from '../src/types/acceptance'

const student: ReviewPerson = {
  role: 'student',
  id: '1',
  account: '20240001',
  name: '学生甲',
}
const teacher: ReviewPerson = {
  role: 'teacher',
  id: '1',
  account: 'teacher01',
  name: '教师甲',
}
const issue: Rectification = {
  id: '7',
  usage_id: '10',
  description: '整理台面',
  assignee: student,
  status: 'assigned',
  result: null,
  created_by: { ...teacher, role: 'administrator' },
  created_at: '2030-06-01 10:00:00',
  updated_at: '2030-06-01 10:00:00',
  resolved_at: null,
}
const detail: ReviewDetail = {
  can_review: true,
  review: {
    usage: {
      id: '10',
      reservation_id: '42',
      started_at: '2030-06-01 09:00:00',
      status: 'pending_acceptance',
      ended_at: '2030-06-01 10:00:00',
      recorded_at: null,
      recorded_by: null,
      submitted_at: '2030-06-01 10:01:00',
      submitted_by: student,
      end_checks: null,
      participants: [],
      operators: [],
      review_revision: 2,
      completed_at: null,
      completed_by: null,
    },
    rectifications: [],
    history: [],
  },
}
function withIssues(
  status: Rectification['status'] = 'assigned',
): ReviewDetail {
  return {
    ...detail,
    review: {
      ...detail.review,
      usage: { ...detail.review.usage, status: 'rectification' },
      rectifications: [{ ...issue, status }],
    },
  }
}
const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})

test('acceptance prevents self-processing, unfinished handovers and completion with unresolved issues', () => {
  assert.equal(canAccept(detail), true)
  assert.match(
    reviewBlockReason({ ...detail, can_review: false }),
    /负责人不能自行/,
  )
  assert.equal(canAccept({ ...detail, can_review: false }), false)
  for (const status of ['in_progress', 'completed'] as const)
    assert.ok(
      reviewBlockReason({
        ...detail,
        review: { ...detail.review, usage: { ...detail.review.usage, status } },
      }),
    )
  const waiting = withIssues()
  assert.equal(canAccept(waiting), false)
  assert.throws(
    () => acceptanceInput(waiting, 'accept', '通过', [], []),
    /尚未全部复查通过/,
  )
  assert.throws(
    () =>
      acceptanceInput(
        { ...detail, can_review: false },
        'rectify',
        '处理',
        [],
        [],
      ),
    /不能自行/,
  )
})

test('rectification assignment preserves role namespaces and sends current versions and canonical identities', () => {
  assert.notEqual(reviewPersonKey(student), reviewPersonKey(teacher))
  const payload = acceptanceInput(
    detail,
    'rectify',
    ' 需整改 ',
    [{ description: ' 整理台面 ', personKey: 'teacher:1' }],
    [student, teacher],
  )
  assert.deepEqual(payload, {
    action: 'rectify',
    revision: 2,
    opinion: '需整改',
    issues: [
      { description: '整理台面', assignee: { role: 'teacher', id: '1' } },
    ],
  })
  assert.throws(
    () => acceptanceInput(detail, 'rectify', '需整改', [], [student]),
    /1—50/,
  )
  assert.throws(
    () =>
      acceptanceInput(
        detail,
        'rectify',
        '需整改',
        [{ description: '问题', personKey: 'teacher:1' }],
        [student],
      ),
    /责任人/,
  )
  assert.throws(
    () => acceptanceInput(detail, 'accept', ' ', [], []),
    /处理意见/,
  )
  assert.deepEqual(acceptanceInput(detail, 'accept', '验收通过', [], []), {
    action: 'accept',
    revision: 2,
    opinion: '验收通过',
  })
})

test('recheck requires submitted results, supports repeated failure and pass, and reassignment discards no history in the payload', () => {
  assert.throws(
    () =>
      rectificationInput(withIssues(), issue, 'recheck', '未完成', 'pass', []),
    /提交结果/,
  )
  const pending = withIssues('pending_review')
  const current = pending.review.rectifications[0]
  for (const decision of ['pass', 'fail'])
    assert.deepEqual(
      rectificationInput(pending, current, 'recheck', '复查意见', decision, []),
      {
        action: 'recheck',
        revision: 2,
        opinion: '复查意见',
        rectification_id: '7',
        decision,
      },
    )
  assert.throws(
    () => rectificationInput(pending, current, 'recheck', '复查意见', '', []),
    /结论/,
  )
  assert.throws(
    () =>
      rectificationInput(
        withIssues('resolved'),
        { ...issue, status: 'resolved' },
        'assign',
        '分派',
        'teacher:1',
        [teacher],
      ),
    /不允许处理/,
  )
  assert.deepEqual(
    rectificationInput(
      pending,
      current,
      'assign',
      '由教师继续处理',
      'teacher:1',
      [teacher],
    ),
    {
      action: 'assign',
      revision: 2,
      opinion: '由教师继续处理',
      rectification_id: '7',
      assignee: { role: 'teacher', id: '1' },
    },
  )
  assert.equal(rectificationResult(' 已重新清理 '), '已重新清理')
  assert.throws(() => rectificationResult(' '), /处理结果/)
})

test('acceptance APIs preserve session, filter, identity and optimistic versions without automatic writes', async () => {
  const calls: [unknown, RequestInit | undefined][] = []
  globalThis.fetch = async (url, init) => {
    calls.push([url, init])
    return Response.json({ rectifications: [], review: detail.review })
  }
  await managedHandovers('2', 'pending_acceptance')
  await usageReview('42')
  const input = acceptanceInput(detail, 'accept', '通过', [], [])
  await saveReview('2', '42', input)
  assert.deepEqual(await assignedRectifications(), [])
  await submitRectificationResult('7', 3, '已处理')
  assert.deepEqual(
    calls.map(([url]) => url),
    [
      '/api/admin/labs/2/handovers?status=pending_acceptance',
      '/api/reservations/42/acceptance',
      '/api/admin/labs/2/handovers/42/review',
      '/api/rectifications/me',
      '/api/rectifications/7/result',
    ],
  )
  assert.deepEqual(JSON.parse(String(calls[2][1]?.body)), input)
  assert.deepEqual(JSON.parse(String(calls[4][1]?.body)), {
    revision: 3,
    result: '已处理',
  })
  for (const [, init] of calls) {
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
  }
  let count = 0
  globalThis.fetch = async () => {
    count++
    throw new Error('offline')
  }
  await assert.rejects(saveReview('2', '42', input), /读取原记录/)
  assert.equal(count, 1)
  globalThis.fetch = async () =>
    Response.json({ message: '记录已更新，请重新读取' }, { status: 409 })
  await assert.rejects(saveReview('2', '42', input), /记录已更新/)
})
