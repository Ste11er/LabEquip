import type { MyReservation } from '../types/resources'
import type {
  UsageInput,
  UsagePerson,
  UsagePersonInput,
  UsageResource,
} from '../types/usage'

const formatter = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

export function shanghaiDateTime(now = Date.now()): string {
  return formatter.format(now).replace(' ', 'T')
}

export function personKey(person: UsagePersonInput): string {
  return `${person.role}:${person.id}`
}

export function usageBlockReason(
  reservation: MyReservation,
  resources: UsageResource[],
  now = Date.now(),
): string {
  if (reservation.status === 'cancelled') return '预约已取消，无法登记使用。'
  const start = Date.parse(
    `${reservation.date}T${reservation.start_time}:00+08:00`,
  )
  const end = Date.parse(`${reservation.date}T${reservation.end_time}:00+08:00`)
  if (now < start) return '预约尚未开始，请在预约时段内登记。'
  if (now >= end) return '预约时段已结束，无法登记开始使用。'
  const scope = resources.filter((resource) =>
    reservation.resource.type === 'laboratory'
      ? resource.laboratory.id === reservation.resource.id
      : resource.type === 'equipment' &&
        resource.id === reservation.resource.id,
  )
  if (!scope.length) return '预约资源暂时无法读取，请刷新登记信息。'
  if (
    scope.some(
      (resource) =>
        resource.status === 'disabled' ||
        resource.laboratory.status === 'disabled',
    )
  ) {
    return '实验室已关闭或预约范围内有停用设备，暂时无法开始使用。'
  }
  return ''
}

export interface OperatorChoice {
  equipmentId: string
  personKey: string
}

export function usageInput(
  reservation: MyReservation,
  startedAt: string,
  attendees: UsagePerson[],
  operators: OperatorChoice[],
  equipment: UsageResource[],
  now = Date.now(),
): UsageInput {
  const normalized = startedAt.length === 16 ? `${startedAt}:00` : startedAt
  const actual = Date.parse(`${normalized}+08:00`)
  const start = Date.parse(
    `${reservation.date}T${reservation.start_time}:00+08:00`,
  )
  const end = Date.parse(`${reservation.date}T${reservation.end_time}:00+08:00`)
  if (
    !Number.isFinite(actual) ||
    actual < start ||
    actual >= end ||
    actual > now
  ) {
    throw new Error('实际开始时间须在预约时段内，且不能晚于当前时间。')
  }
  const allowed = new Set(equipment.map((resource) => resource.id))
  const entries = operators.map((choice) => {
    const person = attendees.find(
      (person) => personKey(person) === choice.personKey,
    )
    if (!allowed.has(choice.equipmentId) || !person) {
      throw new Error('请为每项设备选择已到场的实际操作者。')
    }
    return {
      equipment_id: choice.equipmentId,
      role: person.role,
      id: person.id,
    }
  })
  return {
    started_at: normalized.replace('T', ' '),
    participants: attendees.map(({ role, id }) => ({ role, id })),
    operators: entries.filter(
      (entry, index) =>
        entries.findIndex(
          (other) =>
            other.equipment_id === entry.equipment_id &&
            other.role === entry.role &&
            other.id === entry.id,
        ) === index,
    ),
  }
}
