<script setup lang="ts">
import { ref, watch } from 'vue'
import { previewEquipmentImport, saveEquipmentImport } from '../api/archives'
import type { EquipmentImportPreview } from '../types/archives'
import {
  equipmentColumns,
  equipmentRows,
  readWorkbook,
} from './spreadsheetImport'

const props = defineProps<{
  labId: string
  labName: string
  labCode: string
  disabled: boolean
}>()
const emit = defineEmits<{ busy: [value: boolean]; saved: [count: number] }>()
const file = ref<File | null>(null)
const rows = ref<ReturnType<typeof equipmentRows>>([])
const report = ref<EquipmentImportPreview | null>(null)
const busy = ref(false)
const errorMessage = ref('')

watch(busy, (value) => emit('busy', value))
function selectFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
  rows.value = []
  report.value = null
  errorMessage.value = ''
}
async function preview() {
  if (!file.value || busy.value) return
  busy.value = true
  errorMessage.value = ''
  report.value = null
  try {
    rows.value = equipmentRows(await readWorkbook(file.value))
    report.value = await previewEquipmentImport(
      props.labId,
      rows.value.map(({ data }) => data),
    )
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '设备预览失败。'
  } finally {
    busy.value = false
  }
}
async function commit() {
  if (busy.value || !report.value || report.value.issues.length) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await saveEquipmentImport(
      props.labId,
      rows.value.map(({ data }) => data),
    )
    rows.value = []
    report.value = null
    emit('saved', result.count)
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '导入失败，请重新预览。'
    report.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <details class="archive-history">
    <summary>从 Excel 批量导入设备</summary>
    <fieldset :disabled="busy || disabled">
      <legend>导入到 {{ labName }} · {{ labCode }}</legend>
      <p>读取第一张工作表的表头和设备数据，每批最多 500 台。</p>
      <p>
        列名为
        {{
          equipmentColumns.map(([, label]) => label).join('、')
        }}。设备资格要求可留空，日期可用 Excel 日期或 YYYY-MM-DD 文本。
      </p>
      <label
        >设备 Excel 文件<input type="file" accept=".xlsx" @change="selectFile"
      /></label>
      <button type="button" :disabled="!file" @click="preview">预览设备</button>
    </fieldset>
    <p v-if="busy" role="status">正在处理设备工作表…</p>
    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>
    <template v-if="report">
      <p role="status">
        共 {{ report.count }} 台设备，{{ report.issues.length }} 行需要修正。
      </p>
      <div class="table-scroll">
        <table class="import-table" aria-label="设备导入预览">
          <thead>
            <tr>
              <th scope="col">Excel 行号</th>
              <th
                v-for="[, label] in equipmentColumns"
                :key="label"
                scope="col"
              >
                {{ label }}
              </th>
              <th scope="col">校验结果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="({ line, data }, index) in rows" :key="line">
              <th scope="row">{{ line }}</th>
              <td v-for="[key] in equipmentColumns" :key="key">
                {{ data[key] || '—' }}
              </td>
              <td
                :class="{
                  error: report.issues.some((issue) => issue.index === index),
                }"
              >
                {{
                  report.issues.find((issue) => issue.index === index)
                    ?.message ?? '可导入'
                }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <button
        type="button"
        class="primary"
        :disabled="disabled || busy || !!report.issues.length"
        @click="commit"
      >
        确认导入 {{ report.count }} 台设备
      </button>
    </template>
  </details>
</template>

<style scoped>
fieldset {
  min-width: 0;
  display: grid;
  gap: 10px;
  margin-top: 12px;
  padding: 12px;
}
fieldset p {
  margin: 0;
}
fieldset input {
  display: block;
  width: 100%;
}
fieldset button {
  justify-self: start;
}
.import-table {
  border-collapse: collapse;
  margin: 10px 0;
  width: 100%;
}
.import-table th,
.import-table td {
  text-align: left;
  padding: 8px;
  min-width: 6rem;
  border-bottom: 1px solid var(--line);
}
</style>
