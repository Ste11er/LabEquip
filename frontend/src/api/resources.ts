import type {
  LaboratoryOption,
  Resource,
  ResourceFilters,
  ResourceDetail,
} from '../types/resources'

async function get<T>(path: string): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: AbortSignal.timeout(10_000),
    })
  } catch {
    throw new Error('暂时无法连接资源服务，请稍后重试。')
  }
  let data
  try {
    data = await response.json()
  } catch {
    throw new Error('资源服务返回无效响应，请稍后重试。')
  }
  if (!response.ok) {
    throw new Error(data.message || '资源查询失败，请稍后重试。')
  }
  return data
}

export async function listLaboratories(): Promise<LaboratoryOption[]> {
  return (await get<{ laboratories: LaboratoryOption[] }>('/labs')).laboratories
}

export async function searchResources(
  filters: ResourceFilters,
): Promise<Resource[]> {
  const query = new URLSearchParams()
  if (filters.laboratoryId) query.set('lab_id', filters.laboratoryId)
  if (filters.name.trim()) query.set('name', filters.name.trim())
  const suffix = query.size ? `?${query}` : ''
  return (await get<{ resources: Resource[] }>(`/resources${suffix}`)).resources
}

export function resourceDetail(
  type: Resource['type'],
  id: string,
  date = '',
): Promise<ResourceDetail> {
  const query = date ? `?${new URLSearchParams({ date })}` : ''
  return get(`/resources/${type}/${encodeURIComponent(id)}${query}`)
}
