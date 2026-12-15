import type {
  LaboratoryOption,
  Resource,
  ResourceFilters,
  ResourceDetail,
  EquipmentReservationInput,
  EquipmentReservation,
  MyReservation,
  MyReservationsResult,
  CancellationResult,
  LaboratoryReservationInput,
  LaboratoryReservation,
  ManagedReservation,
  ManagedReservationFilters,
  ClassRosterStudent,
} from '../types/resources'
import type { UsageInput, UsageRecord, UsageResource } from '../types/usage'

const submissionErrors = {
  booking: {
    network: '预约提交结果暂无法确认，请刷新时段确认状态，勿重复提交。',
    response: '预约响应无效，请刷新时段确认状态，勿重复提交。',
  },
  cancellation: {
    network: '取消结果暂无法确认，请刷新本人预约确认状态，勿重复操作。',
    response: '取消响应无效，请刷新本人预约确认状态，勿重复操作。',
  },
  usage: {
    network: '登记结果暂无法确认，请读取登记记录后再操作。',
    response: '登记响应无效，请读取登记记录确认结果。',
  },
  roster: {
    network: '暂时无法校验班级名单，请稍后重试。',
    response: '班级名单校验响应无效，请稍后重试。',
  },
  managedCancellation: {
    network: '撤销结果暂无法确认，请刷新预约安排。',
    response: '撤销响应无效，请刷新预约安排确认状态。',
  },
  reschedule: {
    network: '改约结果暂无法确认，请刷新本人预约。',
    response: '改约响应无效，请刷新本人预约确认结果。',
  },
}

async function request<T>(
  path: string,
  body?: object,
  operation: keyof typeof submissionErrors = 'booking',
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      cache: 'no-store',
      signal: AbortSignal.timeout(10_000),
    })
  } catch {
    throw new Error(
      body === undefined
        ? '暂时无法连接资源服务，请稍后重试。'
        : submissionErrors[operation].network,
    )
  }
  let data
  try {
    data = await response.json()
  } catch {
    throw new Error(
      body === undefined
        ? '资源服务返回无效响应，请稍后重试。'
        : submissionErrors[operation].response,
    )
  }
  if (!response.ok) {
    throw new Error(data.message || '资源查询失败，请稍后重试。')
  }
  return data
}

export async function listLaboratories(): Promise<LaboratoryOption[]> {
  return (await request<{ laboratories: LaboratoryOption[] }>('/labs'))
    .laboratories
}

export async function searchResources(
  filters: ResourceFilters,
): Promise<Resource[]> {
  const query = new URLSearchParams()
  if (filters.laboratoryId) query.set('lab_id', filters.laboratoryId)
  if (filters.name.trim()) query.set('name', filters.name.trim())
  const suffix = query.size ? `?${query}` : ''
  return (await request<{ resources: Resource[] }>(`/resources${suffix}`))
    .resources
}

export function resourceDetail(
  type: Resource['type'],
  id: string,
  date = '',
  rescheduleId = '',
): Promise<ResourceDetail> {
  const query = new URLSearchParams()
  if (date) query.set('date', date)
  if (rescheduleId) query.set('reschedule_id', rescheduleId)
  return request(
    `/resources/${type}/${encodeURIComponent(id)}${query.size ? '?' + query : ''}`,
  )
}

export function rescheduleReservation(
  id: string,
  interval: Pick<
    EquipmentReservationInput,
    'date' | 'start_minute' | 'end_minute'
  >,
): Promise<{ message: string }> {
  return request(
    `/reservations/${encodeURIComponent(id)}/reschedule`,
    interval,
    'reschedule',
  )
}

export async function bookEquipment(
  input: EquipmentReservationInput,
): Promise<EquipmentReservation> {
  return (
    await request<{ reservation: EquipmentReservation }>(
      '/reservations/equipment',
      input,
    )
  ).reservation
}

export function myReservations(): Promise<MyReservationsResult> {
  return request('/reservations/me')
}

export async function myReservation(id: string): Promise<MyReservation> {
  return (
    await request<{ reservation: MyReservation }>(
      `/reservations/${encodeURIComponent(id)}`,
    )
  ).reservation
}

export function cancelReservation(
  id: string,
  reason = '',
): Promise<CancellationResult> {
  return request(
    `/reservations/${encodeURIComponent(id)}/cancel`,
    { reason },
    'cancellation',
  )
}

export function reservationUsage(
  id: string,
): Promise<{ usage: UsageRecord | null; resources: UsageResource[] }> {
  return request(`/reservations/${encodeURIComponent(id)}/usage`)
}

export function registerUsage(
  id: string,
  input: UsageInput & { confirmed: true },
): Promise<{ message: string; usage: UsageRecord }> {
  return request(
    `/reservations/${encodeURIComponent(id)}/usage`,
    input,
    'usage',
  )
}

export async function bookLaboratory(
  input: LaboratoryReservationInput,
): Promise<LaboratoryReservation> {
  return (
    await request<{ reservation: LaboratoryReservation }>(
      '/reservations/laboratory',
      input,
    )
  ).reservation
}

export function managedReservations(
  labId: string,
  filters: ManagedReservationFilters,
): Promise<{ timezone: 'Asia/Shanghai'; reservations: ManagedReservation[] }> {
  const query = new URLSearchParams()
  if (filters.from) query.set('from', filters.from)
  if (filters.to) query.set('to', filters.to)
  if (filters.equipmentId) query.set('equipment_id', filters.equipmentId)
  if (filters.status) query.set('status', filters.status)
  return request(
    `/admin/labs/${encodeURIComponent(labId)}/reservations${query.size ? '?' + query : ''}`,
  )
}

export function cancelManagedReservation(
  labId: string,
  id: string,
  reason: string,
): Promise<CancellationResult> {
  return request(
    `/admin/labs/${encodeURIComponent(labId)}/reservations/${encodeURIComponent(id)}/cancel`,
    { reason },
    'managedCancellation',
  )
}

export async function previewClassRoster(
  labId: string,
  accounts: string[],
): Promise<ClassRosterStudent[]> {
  return (
    await request<{ students: ClassRosterStudent[] }>(
      `/reservations/laboratory/${encodeURIComponent(labId)}/participants/preview`,
      { accounts },
      'roster',
    )
  ).students
}
