<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { listLaboratories, searchResources } from '../api/resources'
import type { LaboratoryOption, Resource } from '../types/resources'
import ResourceDetailView from './ResourceDetailView.vue'

defineProps<{ canBookEquipment: boolean }>()

const laboratories = ref<LaboratoryOption[]>([])
const resources = ref<Resource[]>([])
const laboratoryId = ref('')
const name = ref('')
const loading = ref(true)
const errorMessage = ref('')
const selectedResource = ref<Resource | null>(null)

async function search() {
  loading.value = true
  errorMessage.value = ''
  resources.value = []
  selectedResource.value = null
  try {
    const [options, results] = await Promise.all([
      listLaboratories(),
      searchResources({ laboratoryId: laboratoryId.value, name: name.value }),
    ])
    laboratories.value = options
    resources.value = results
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '资源查询失败，请稍后重试。'
  } finally {
    loading.value = false
  }
}

async function reset() {
  laboratoryId.value = ''
  name.value = ''
  await search()
}

function statusLabel(resource: Resource): string {
  if (resource.status === 'active') return '正常'
  return resource.type === 'laboratory' ? '已关闭' : '已停用'
}

onMounted(search)
</script>

<template>
  <section class="resource-catalog" aria-labelledby="catalog-heading">
    <h2 id="catalog-heading">场地与设备查询</h2>
    <p class="catalog-intro">
      查询各实验室的场地和设备，了解资源用途与运行状态。
    </p>
    <form class="resource-filters" @submit.prevent="search">
      <fieldset :disabled="loading">
        <div class="filter-field">
          <label for="resource-laboratory">实验室</label>
          <select id="resource-laboratory" v-model="laboratoryId">
            <option value="">全部实验室</option>
            <option v-for="lab in laboratories" :key="lab.id" :value="lab.id">
              {{ lab.code }} · {{ lab.name }}
            </option>
          </select>
        </div>
        <div class="filter-field">
          <label for="resource-name">资源名称</label>
          <input
            id="resource-name"
            v-model="name"
            type="search"
            placeholder="输入场地或设备名称"
          />
        </div>
        <button type="submit">{{ loading ? '查询中…' : '查询' }}</button>
        <button type="button" class="reset-button" @click="reset">重置</button>
      </fieldset>
    </form>
    <p v-if="loading" role="status">正在查询资源…</p>
    <p v-else-if="errorMessage" class="catalog-error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else>
      <p v-if="resources.length === 0" role="status">
        未找到符合条件的场地或设备，请调整筛选条件。
      </p>
      <template v-else>
        <p role="status">共 {{ resources.length }} 项资源</p>
        <div class="resource-table-scroll">
          <table>
            <caption class="visually-hidden">
              场地与设备查询结果
            </caption>
            <thead>
              <tr>
                <th scope="col">资源</th>
                <th scope="col">所属实验室</th>
                <th scope="col">地点</th>
                <th scope="col">用途</th>
                <th scope="col">运行状态</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="resource in resources"
                :key="`${resource.type}-${resource.id}`"
              >
                <th scope="row">
                  <button
                    type="button"
                    class="detail-link"
                    @click="selectedResource = resource"
                  >
                    {{ resource.name }} · 查看详情
                  </button>
                  <small>
                    {{ resource.type === 'laboratory' ? '场地' : '设备' }} ·
                    {{ resource.code }}
                  </small>
                </th>
                <td>
                  {{ resource.laboratory.name }}
                  <small>{{ resource.laboratory.code }}</small>
                </td>
                <td>{{ resource.location || '未填写' }}</td>
                <td>{{ resource.purpose || '未填写' }}</td>
                <td>
                  <span
                    :class="
                      resource.status === 'active' ? 'active' : 'disabled'
                    "
                  >
                    {{ statusLabel(resource) }}
                  </span>
                  <small
                    v-if="
                      resource.type === 'equipment' &&
                      resource.laboratory.status === 'disabled'
                    "
                    class="disabled"
                    >所属实验室已关闭</small
                  >
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </template>
    <ResourceDetailView
      v-if="selectedResource"
      :key="`${selectedResource.type}-${selectedResource.id}`"
      :resource="selectedResource"
      :can-book-equipment="canBookEquipment"
      @close="selectedResource = null"
    />
  </section>
</template>

<style scoped>
.resource-catalog {
  margin-top: 36px;
  padding-top: 16px;
  border-top: 1px solid #cbd5e1;
}
.catalog-intro {
  color: #475569;
  line-height: 1.6;
}
.resource-filters fieldset {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px;
  border: 0;
  padding: 0;
}
.filter-field {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 1 220px;
  min-width: 0;
}
input,
select,
button {
  box-sizing: border-box;
  padding: 10px 12px;
  min-height: 44px;
  border: 1px solid #94a3b8;
  border-radius: 6px;
  font: inherit;
}
select,
input {
  width: 100%;
  background: white;
  color: inherit;
}
button {
  background: #1e40af;
  color: white;
  cursor: pointer;
}
.reset-button {
  background: white;
  color: #1e40af;
}
button:disabled {
  opacity: 0.6;
  cursor: wait;
}
.detail-link {
  padding: 0;
  border: 0;
  min-height: 36px;
  background: transparent;
  color: #1e40af;
  text-align: left;
  text-decoration: underline;
}
.resource-table-scroll {
  overflow-x: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
  line-height: 1.6;
}
th,
td {
  padding: 14px 12px;
  border-bottom: 1px solid #e2e8f0;
  vertical-align: top;
  min-width: 110px;
  overflow-wrap: anywhere;
}
thead {
  background: #e2e8f0;
}
tbody th {
  font-weight: 600;
}
small {
  display: block;
  color: #475569;
  font-weight: 400;
}
.active {
  color: #166534;
}
.disabled,
.catalog-error {
  color: #b91c1c;
}
.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
