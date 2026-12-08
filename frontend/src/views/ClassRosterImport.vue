<script setup lang="ts">
import { computed, ref } from 'vue'
import { previewClassRoster } from '../api/resources'
import type { ClassRosterStudent } from '../types/resources'
import { readWorkbook, rosterAccounts } from './spreadsheetImport'

const props = defineProps<{ labId: string }>()
const emit = defineEmits<{ apply: [accounts: string[]] }>()
const input = ref('')
const file = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const students = ref<ClassRosterStudent[] | null>(null)
const busy = ref(false)
const errorMessage = ref('')
const notice = ref('')
const labels = {
  admitted: '可加入',
  unmatched: '未匹配学号',
  not_admitted: '缺少实验室准入',
  owner: '当前负责人',
}
const admitted = computed(
  () => students.value?.filter(({ status }) => status === 'admitted') ?? [],
)

function clearPreview() {
  students.value = null
  notice.value = ''
  errorMessage.value = ''
}
function selectFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
  clearPreview()
}
function clearFile() {
  if (fileInput.value) fileInput.value.value = ''
  file.value = null
  clearPreview()
}
async function preview() {
  clearPreview()
  busy.value = true
  try {
    const rows = file.value
      ? await readWorkbook(file.value)
      : input.value.split(/\r?\n/).map((line) => line.split('\t'))
    students.value = await previewClassRoster(props.labId, rosterAccounts(rows))
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '无法读取班级名单。'
  } finally {
    busy.value = false
  }
}
function apply() {
  emit(
    'apply',
    admitted.value.map(({ account }) => account),
  )
  notice.value = '已将可加入的学生合并到参与者名单。'
  students.value = null
}
</script>

<template>
  <details class="archive-history">
    <summary>按班级导入参与者</summary>
    <fieldset :disabled="busy">
      <legend>班级名单</legend>
      <label
        >班级 Excel 名单<input
          ref="fileInput"
          type="file"
          accept=".xlsx"
          @change="selectFile"
      /></label>
      <button v-if="file" type="button" @click="clearFile">移除文件</button>
      <label v-if="!file"
        >粘贴学号列<textarea v-model="input" rows="4" @input="clearPreview" />
      </label>
      <p>
        每批最多 500 行。多列名单请在首行标明「学号」。有前导零的学号请在 Excel
        中存为文本。
      </p>
      <button type="button" :disabled="!file && !input.trim()" @click="preview">
        预览参与者
      </button>
    </fieldset>
    <p v-if="busy" role="status">正在核对班级名单…</p>
    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <template v-if="students">
      <p role="status">
        {{ students.length }} 个不同学号，{{ admitted.length }} 人可加入。
      </p>
      <ul class="roster-results" aria-label="班级名单预览">
        <li v-for="student in students" :key="student.account">
          {{ student.account }} {{ student.name }} ·
          {{ labels[student.status] }}
          <small v-if="student.duplicates"
            >（另有 {{ student.duplicates }} 次重复）</small
          >
        </li>
      </ul>
      <button type="button" :disabled="!admitted.length" @click="apply">
        加入可预约学生
      </button>
    </template>
  </details>
</template>

<style scoped>
.roster-results {
  max-height: 16rem;
  overflow: auto;
  padding-left: 1.5rem;
}
.roster-results li + li {
  margin-top: 0.35rem;
}
</style>
