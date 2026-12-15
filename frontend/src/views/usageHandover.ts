import type {
  CheckAnswer,
  HandoverInput,
  PhotoInput,
  UsageAttachment,
  UsageChecklist,
  UsageRecord,
} from '../types/usage'

export const usageStatusLabels: Record<UsageRecord['status'], string> = {
  in_progress: '使用中',
  pending_acceptance: '待验收',
  rectification: '整改中',
  completed: '交接完成',
}
export function usageStatusLabel(usage: UsageRecord): string {
  if (usage.status === 'in_progress' && usage.ended_at)
    return usage.handover ? '待接收人确认' : '已结束，未提交检查'
  return usageStatusLabels[usage.status]
}
export interface HandoverForm {
  endedAt: string
  equipmentCondition: string
  environmentRestoration: string
  anomalies: string
  itemHandover: string
}
export function blankAnswers(checklist: UsageChecklist): CheckAnswer[] {
  return checklist.items.map((item) => ({
    id: item.id,
    value: null,
    attachment_ids: [],
  }))
}
export function checklistInput(config: UsageChecklist): UsageChecklist {
  if (config.items.length > 50)
    throw new Error('每个实验室最多配置 50 项检查。')
  const ids = new Set<string>()
  const items = config.items.map((item) => {
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(item.id) || ids.has(item.id))
      throw new Error(
        '检查项编号须唯一，使用 1—64 个字母、数字、下划线或连字符。',
      )
    if (!item.label.trim() || item.label.trim().length > 200)
      throw new Error('检查项名称须为 1—200 个字符。')
    ids.add(item.id)
    return {
      id: item.id,
      label: item.label.trim(),
      kind: item.kind,
      required: item.required,
      photo_required: item.photo_required,
    }
  })
  return { revision: config.revision, items }
}
export function handoverInput(
  usage: UsageRecord,
  config: UsageChecklist,
  form: HandoverForm,
  answers: CheckAnswer[],
  selected: string[],
  photos: UsageAttachment[],
  now = Date.now(),
): HandoverInput {
  if (usage.status !== 'in_progress')
    throw new Error('结束检查已提交，请读取原记录。')
  const normalized =
    form.endedAt.length === 16 ? `${form.endedAt}:00` : form.endedAt
  const end = Date.parse(`${normalized}+08:00`)
  if (
    !Number.isFinite(end) ||
    end < Date.parse(usage.started_at.replace(' ', 'T') + '+08:00') ||
    end > now
  )
    throw new Error('实际结束时间不能早于开始时间或晚于当前时间。')
  for (const value of [
    form.equipmentCondition,
    form.environmentRestoration,
    form.anomalies,
  ]) {
    if (!value.trim() || value.trim().length > 5000)
      throw new Error('请填写设备状况、环境恢复和异常说明，无异常请填“无”。')
  }
  if (form.itemHandover.length > 5000)
    throw new Error('物品交接说明最多 5000 字符。')
  const attachment_ids = [...new Set(selected)]
  if (attachment_ids.some((id) => !photos.some((photo) => photo.id === id)))
    throw new Error('请重新读取本次使用的照片列表。')
  const checks = config.items.map((item) => {
    const answer = answers.find((answer) => answer.id === item.id)
    const value =
      typeof answer?.value === 'string'
        ? answer.value.trim() || null
        : (answer?.value ?? null)
    if (item.required && value === null)
      throw new Error(`请完成“${item.label}”。`)
    if (
      value !== null &&
      typeof value !== (item.kind === 'text' ? 'string' : 'boolean')
    )
      throw new Error(`请检查“${item.label}”的回答。`)
    if (typeof value === 'string' && value.length > 5000)
      throw new Error(`“${item.label}”最多 5000 字符。`)
    const photoIds = [...new Set(answer?.attachment_ids || [])]
    if (photoIds.some((id) => !attachment_ids.includes(id)))
      throw new Error(`请将“${item.label}”的照片选入本次提交。`)
    if (item.photo_required && !photoIds.length)
      throw new Error(`请为“${item.label}”关联照片。`)
    return { id: item.id, value, attachment_ids: photoIds }
  })
  return {
    checklist_revision: config.revision,
    ended_at: normalized.replace('T', ' '),
    equipment_condition: form.equipmentCondition.trim(),
    environment_restoration: form.environmentRestoration.trim(),
    anomalies: form.anomalies.trim(),
    item_handover: form.itemHandover.trim(),
    attachment_ids,
    checks,
  }
}
export function validatePhoto(
  file: Pick<File, 'name' | 'size' | 'type'>,
): asserts file is Pick<File, 'name' | 'size' | 'type'> & {
  type: PhotoInput['content_type']
} {
  if (
    !file.name.trim() ||
    file.name.length > 255 ||
    !['image/png', 'image/jpeg'].includes(file.type) ||
    file.size < 1 ||
    file.size > 5 * 1024 * 1024
  )
    throw new Error(
      '请选择不超过 5 MiB 的 PNG 或 JPEG 照片，文件名最多 255 字符。',
    )
}
export async function photoInput(file: File): Promise<PhotoInput> {
  validatePhoto(file)
  const data = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1]!)
    reader.onerror = () => reject(new Error('照片读取失败，请重新选择。'))
    reader.readAsDataURL(file)
  })
  return { name: file.name, content_type: file.type, data_base64: data }
}
