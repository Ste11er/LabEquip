import type { AuthenticatedUser } from '../types/auth'
import type {
  FaultInput,
  FaultPreview,
  FaultReport,
  FaultTarget,
  FaultVerification,
} from '../types/faults'

export const faultStatusLabels = {
  reported: '待核实',
  dismissed: '核实不成立',
  confirmed: '故障已确认',
  processing: '处理中',
  pending_review: '待复查',
  resolved: '已解决',
  archived: '已归档',
}
export const faultRepairStatusLabels = {
  pending_review: '待复查',
  rejected: '复查不通过',
  passed: '复查通过',
}
export const faultActionLabels = {
  report: '上报故障',
  attachment: '补充照片',
  dismiss: '核实不成立',
  disable: '确认停用',
  handling: '记录现场处置',
  repair: '登记维修结果',
  repair_review: '复查维修结果',
  start: '开始处理',
  archive: '故障归档',
}
export const faultTargetKey = (target: FaultTarget) =>
  `${target.type}:${target.id}`
export function isFaultReporter(
  fault: FaultReport,
  user: AuthenticatedUser,
): boolean {
  return fault.reporter.role === user.role && fault.reporter.id === user.id
}
export function faultInput(
  targetKey: string,
  targets: FaultTarget[],
  description: string,
  reservation = '',
): FaultInput {
  const target = targets.find((item) => faultTargetKey(item) === targetKey)
  if (!target) throw new Error('请选择本次使用涉及的资源。')
  const text = faultText(description, '故障描述')
  const id = reservation.trim()
  if (id && !/^[1-9][0-9]{0,17}$/.test(id))
    throw new Error('关联预约编号须为有效的数字编号。')
  return {
    resource_type: target.type,
    resource_id: target.id,
    description: text,
    ...(id ? { reservation_id: id } : {}),
  }
}
export function faultText(value: string, label: string, max = 5000): string {
  const text = value.trim()
  if (!text || text.length > max)
    throw new Error(`${label}须为 1—${max} 字符。`)
  return text
}
export function faultVerification(
  fault: FaultReport,
  decision: 'dismiss' | 'disable',
  opinion: string,
  preview: FaultPreview | null,
  confirmed: boolean,
): FaultVerification {
  if (fault.status !== 'reported')
    throw new Error('故障已核实，请读取处理结果。')
  const common = {
    revision: fault.revision,
    opinion: faultText(opinion, '核实意见'),
  }
  if (decision === 'dismiss') return { ...common, decision }
  if (!preview || preview.revision !== fault.revision)
    throw new Error('请重新预览停用影响。')
  if (!confirmed) throw new Error('请核对并确认待取消预约和保留的使用记录。')
  return {
    ...common,
    decision,
    resource_status: preview.resource_status,
    cancel_reservation_ids: [...preview.impact.cancel_reservation_ids],
    retain_reservation_ids: [...preview.impact.retain_reservation_ids],
  }
}
export function faultClock(minute: number): string {
  return `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`
}
