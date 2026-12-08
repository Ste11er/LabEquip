import type { AdministratorOption, ArchiveSnapshot } from '../types/archives'

export const archiveActionLabels = {
  laboratory: '实验室资料',
  equipment: '设备档案',
  managers: '管理员关系',
}

const fieldLabels = {
  code: '编号',
  name: '名称',
  location: '位置',
  purpose: '用途',
  model: '型号',
  purchased_on: '购入日期',
  accepted_on: '验收日期',
  responsible_person: '负责人',
  qualification_requirement: '设备资格要求',
  laboratory_id: '归属实验室',
  status: '运行状态',
}

function describe(value: unknown) {
  return value === null || value === undefined || value === ''
    ? '未填写'
    : String(value)
}

export function archiveChanges(
  before: ArchiveSnapshot,
  after: ArchiveSnapshot,
) {
  const oldFields = Array.isArray(before) ? null : before
  const newFields = Array.isArray(after) ? null : after
  return Object.entries(fieldLabels)
    .filter(([key]) => oldFields?.[key] !== newFields?.[key])
    .map(([key, label]) => ({
      label,
      value: `${describe(oldFields?.[key])} → ${describe(newFields?.[key])}`,
    }))
}

export function managerNames(
  snapshot: ArchiveSnapshot,
  administrators: AdministratorOption[],
) {
  if (!Array.isArray(snapshot)) return '无'
  return (
    snapshot
      .map((id) => {
        const person = administrators.find((a) => a.id === id)
        return person ? `${person.name}（${person.account}）` : id
      })
      .join('、') || '无'
  )
}
