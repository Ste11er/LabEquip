import type {
  Archives,
  EquipmentImportPreview,
  EquipmentImportRow,
} from '../types/archives'
import type { OpeningConfirmation } from '../types/conditions'
async function request<T>(
  labId: string,
  action = '',
  body?: object,
  section: 'archives' | 'conditions' = 'archives',
): Promise<T> {
  let response: Response
  try {
    response = await fetch(
      `/api/admin/labs/${encodeURIComponent(labId)}/${section}${action ? '/' + action : ''}`,
      {
        method: body === undefined ? 'GET' : 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers:
          body === undefined ? {} : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(10_000),
      },
    )
  } catch {
    throw new Error(
      body === undefined
        ? '档案服务暂不可用，请稍后重试。'
        : '保存结果暂无法确认，请刷新档案后检查，勿重复提交。',
    )
  }
  let result
  try {
    result = await response.json()
  } catch {
    throw new Error('档案响应无效，请刷新确认结果。')
  }
  if (!response.ok) throw new Error(result.message || '档案操作失败。')
  return result
}
export function loadArchives(labId: string): Promise<Archives> {
  return request(labId)
}
export function saveArchive(
  labId: string,
  action: 'laboratory' | 'equipment' | 'managers',
  body: object,
): Promise<{ message: string }> {
  return request(labId, action, body)
}

export function previewEquipmentImport(
  labId: string,
  rows: EquipmentImportRow[],
): Promise<EquipmentImportPreview> {
  return request(labId, 'equipment-import', { commit: false, rows })
}

export function saveEquipmentImport(
  labId: string,
  rows: EquipmentImportRow[],
): Promise<{ count: number; message: string }> {
  return request(labId, 'equipment-import', { commit: true, rows })
}

export function loadConditions(
  labId: string,
): Promise<import('../types/conditions').ResourceConditions> {
  return request(labId, '', undefined, 'conditions')
}
export function saveConditions(
  labId: string,
  action: 'opening' | 'permission' | 'category' | 'requirement' | 'student',
  body: object,
): Promise<{ message: string; cancelled_reservation_ids: string[] }> {
  return request(labId, action, body, 'conditions')
}

export function previewOpenings(
  labId: string,
  body: object,
): Promise<{ confirmation: OpeningConfirmation | null }> {
  return request(labId, 'opening', { ...body, preview: true }, 'conditions')
}
