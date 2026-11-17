import type {
  ReviewDetail,
  ReviewInput,
  ReviewPerson,
  Rectification,
} from '../types/acceptance'

export const rectificationStatusLabels = {
  assigned: '待处理',
  pending_review: '待复查',
  resolved: '已解决',
}
export const reviewActionLabels = {
  accept: '验收通过',
  rectify: '分派整改',
  assign: '重新分派',
  result: '提交处理结果',
  recheck_pass: '复查通过',
  recheck_fail: '复查不通过',
}
export const reviewRoleLabels = {
  student: '学生',
  teacher: '教师',
  administrator: '管理员',
}
export function reviewPersonKey(
  person: Pick<ReviewPerson, 'role' | 'id'>,
): string {
  return `${person.role}:${person.id}`
}
export interface IssueDraft {
  description: string
  personKey: string
}
export function reviewBlockReason(detail: ReviewDetail): string {
  if (!detail.can_review)
    return '当前账号不能处理这项交接。使用负责人不能自行验收、分派或复查。'
  if (detail.review.usage.status === 'completed')
    return '交接已完成，处理记录已保留。'
  if (detail.review.usage.status === 'in_progress')
    return '负责人尚未提交结束检查。'
  return ''
}
export function canAccept(detail: ReviewDetail): boolean {
  return (
    !reviewBlockReason(detail) &&
    detail.review.usage.status === 'pending_acceptance' &&
    detail.review.rectifications.every((issue) => issue.status === 'resolved')
  )
}
function text(value: string, label: string): string {
  if (!value.trim() || value.trim().length > 5000)
    throw new Error(`${label}须为 1—5000 字符。`)
  return value.trim()
}
function assignee(
  key: string,
  people: ReviewPerson[],
): Pick<ReviewPerson, 'role' | 'id'> {
  const person = people.find((person) => reviewPersonKey(person) === key)
  if (!person) throw new Error('请选择当前可分派的责任人。')
  return { role: person.role, id: person.id }
}
export function acceptanceInput(
  detail: ReviewDetail,
  action: 'accept' | 'rectify',
  opinion: string,
  drafts: IssueDraft[],
  people: ReviewPerson[],
): ReviewInput {
  const blocked = reviewBlockReason(detail)
  if (blocked) throw new Error(blocked)
  const input: ReviewInput = {
    action,
    revision: detail.review.usage.review_revision,
    opinion: text(opinion, '处理意见'),
  }
  if (action === 'accept') {
    if (!canAccept(detail))
      throw new Error('关联问题尚未全部复查通过，不能完成交接。')
  } else {
    if (!drafts.length || drafts.length > 50)
      throw new Error('每次须分派 1—50 项整改。')
    input.issues = drafts.map((draft) => ({
      description: text(draft.description, '问题描述'),
      assignee: assignee(draft.personKey, people),
    }))
  }
  return input
}
export function rectificationInput(
  detail: ReviewDetail,
  issue: Rectification,
  action: 'assign' | 'recheck',
  opinion: string,
  choice: string,
  people: ReviewPerson[],
): ReviewInput {
  const blocked = reviewBlockReason(detail)
  if (blocked) throw new Error(blocked)
  if (
    detail.review.usage.status !== 'rectification' ||
    issue.status === 'resolved' ||
    !detail.review.rectifications.some((item) => item.id === issue.id)
  )
    throw new Error('该整改当前不允许处理，请重新读取。')
  const input: ReviewInput = {
    action,
    revision: detail.review.usage.review_revision,
    opinion: text(opinion, '处理意见'),
    rectification_id: issue.id,
  }
  if (action === 'assign') input.assignee = assignee(choice, people)
  else {
    if (issue.status !== 'pending_review')
      throw new Error('请等待责任人提交结果后复查。')
    if (choice !== 'pass' && choice !== 'fail')
      throw new Error('请选择复查结论。')
    input.decision = choice
  }
  return input
}
export function rectificationResult(value: string): string {
  return text(value, '处理结果')
}
