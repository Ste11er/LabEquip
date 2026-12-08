import type { CellValue, SheetData } from 'read-excel-file/browser'
import type { EquipmentImportRow } from '../types/archives'

export async function readWorkbook(file: File): Promise<SheetData> {
  if (!/\.xlsx$/i.test(file.name) || file.size > 5 * 1024 * 1024)
    throw new Error('请选择不超过 5 MiB 的 .xlsx 文件。')
  const { readSheet } = await import('read-excel-file/browser')
  try {
    return await readSheet(file)
  } catch {
    throw new Error('无法读取 Excel 的第一张工作表，请检查文件。')
  }
}

function cellText(value: CellValue | null | undefined): string {
  if (value instanceof Date) return value.toISOString().slice(0, 10)
  return value == null ? '' : String(value).trim()
}

export function rosterAccounts(rows: SheetData): string[] {
  const first = rows.findIndex((row) => row.some((cell) => cellText(cell)))
  if (first === -1) throw new Error('请填写班级名单。')
  const header = rows[first].map(cellText)
  const column = header.findIndex((label) =>
    ['学号', '学生学号'].includes(label),
  )
  if (
    column < 0 &&
    rows.some((row) => row.slice(1).some((cell) => cellText(cell)))
  )
    throw new Error('多列名单请在首行标明“学号”，或只粘贴学号列。')
  const accounts = rows
    .slice(column < 0 ? first : first + 1)
    .map((row) => row[Math.max(column, 0)])
    .filter((cell) => cellText(cell))
    .map((cell) => {
      if (
        typeof cell === 'number' &&
        (!Number.isInteger(cell) || Math.abs(cell) >= 1e15)
      )
        throw new Error('请将长学号设为文本，以免 Excel 丢失数字。')
      if (typeof cell !== 'number' && typeof cell !== 'string')
        throw new Error('学号列应填写学号文本。')
      return cellText(cell)
    })
  if (!accounts.length || accounts.length > 500)
    throw new Error('每批可校验 1—500 个学号。')
  return accounts
}

export const equipmentColumns = [
  ['code', '设备编号'],
  ['name', '设备名称'],
  ['model', '型号'],
  ['purchased_on', '购入日期'],
  ['accepted_on', '验收日期'],
  ['responsible_person', '设备负责人'],
  ['purpose', '用途'],
  ['qualification_requirement', '设备资格要求'],
] as const

export function equipmentRows(
  sheet: SheetData,
): { line: number; data: EquipmentImportRow }[] {
  const header = sheet[0]?.map(cellText) ?? []
  const positions = equipmentColumns.map(([key, label]) => {
    const index = header.indexOf(label)
    if (index < 0 && key !== 'qualification_requirement')
      throw new Error(`首行缺少“${label}”列。`)
    if (index !== header.lastIndexOf(label))
      throw new Error(`首行重复填写“${label}”列。`)
    return { key, index }
  })
  const rows = sheet.slice(1).flatMap((row, i) => {
    if (!row.some((cell) => cellText(cell))) return []
    const data = Object.fromEntries(
      positions.map(({ key, index }) => [key, cellText(row[index])]),
    ) as EquipmentImportRow
    if (
      typeof row[positions[0].index] === 'number' &&
      Math.abs(Number(data.code)) >= 1e15
    )
      throw new Error(
        `第 ${i + 2} 行设备编号过长，请在 Excel 中按文本保存编号。`,
      )
    return [{ line: i + 2, data }]
  })
  if (!rows.length || rows.length > 500)
    throw new Error('每批可导入 1—500 台设备。')
  return rows
}
