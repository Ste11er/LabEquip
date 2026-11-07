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
} from '../types/resources'

async function request<T>(
  path: string,
  body?: object,
  operation: 'booking' | 'cancellation' = 'booking',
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
        : operation === 'cancellation'
          ? '取消结果暂无法确认，请刷新本人预约确认状态，勿重复操作。'
          : '预约提交结果暂无法确认，请刷新时段确认状态，勿重复提交。',
    )
  }
  let data
  try {
    data = await response.json()
  } catch {
    throw new Error(
      body === undefined
        ? '资源服务返回无效响应，请稍后重试。'
        : operation === 'cancellation'
          ? '取消响应无效，请刷新本人预约确认状态，勿重复操作。'
          : '预约响应无效，请刷新时段确认状态，勿重复提交。',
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
): Promise<ResourceDetail> {
  const query = date ? `?${new URLSearchParams({ date })}` : ''
  return request(`/resources/${type}/${encodeURIComponent(id)}${query}`)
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
  if (filters.date) query.set('date', filters.date)
  if (filters.equipmentId) query.set('equipment_id', filters.equipmentId)
  if (filters.status) query.set('status', filters.status)
  return request(
    `/admin/labs/${encodeURIComponent(labId)}/reservations${query.size ? '?' + query : ''}`,
  )
}
