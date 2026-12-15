<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { loadEquipmentChecks } from '../api/handover'
import type { ResourceDateFilters } from '../types/resources'
import type { EquipmentCheckOverview } from '../types/usage'

const props = defineProps<{
  labId: string
  equipmentOptions: { id: string; code: string; name: string }[]
}>()
const emit = defineEmits<{ review: [reservationId: string] }>()
const emptyFilters: ResourceDateFilters = { from: '', to: '', equipmentId: '' }
const filters = reactive({ ...emptyFilters })
const equipment = ref<EquipmentCheckOverview[]>([])
const pendingOnly = ref(false)
const loading = ref(true)
const error = ref('')
const progressLabels = {
  in_use: '尚未结束',
  unsubmitted: '未提交检查',
  waiting_for_handover: '待接收确认',
  submitted: '已提交检查',
  accepted: '已验收',
}
const pending = computed(
  () =>
    new Set(
      equipment.value
        .flatMap((item) => item.checks)
        .filter((check) => check.progress !== 'accepted')
        .map((check) => check.reservation_id),
    ).size,
)
const visible = computed(() =>
  pendingOnly.value
    ? equipment.value
        .map((item) => ({
          ...item,
          checks: item.checks.filter((check) => check.progress !== 'accepted'),
        }))
        .filter((item) => item.checks.length)
    : equipment.value,
)

async function refresh() {
  if (filters.from && filters.to && filters.from > filters.to) {
    error.value = '起始日期须早于或等于截止日期。'
    return
  }
  loading.value = true
  error.value = ''
  try {
    equipment.value = (
      await loadEquipmentChecks(props.labId, filters)
    ).equipment
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '设备检查总览读取失败。'
  } finally {
    loading.value = false
  }
}
function reset() {
  Object.assign(filters, emptyFilters)
  void refresh()
}
onMounted(refresh)
</script>

<template>
  <section class="handover-section" aria-labelledby="equipment-checks-title">
    <h3 id="equipment-checks-title">设备状态与结束检查</h3>
    <form class="schedule-filters" @submit.prevent="refresh">
      <fieldset :disabled="loading">
        <label>起始日期<input v-model="filters.from" type="date" /></label>
        <label>截止日期<input v-model="filters.to" type="date" /></label>
        <label>
          设备
          <select v-model="filters.equipmentId">
            <option value="">全部设备</option>
            <option
              v-for="item in equipmentOptions"
              :key="item.id"
              :value="item.id"
            >
              {{ item.name }} · {{ item.code }}
            </option>
          </select>
        </label>
        <button class="primary" type="submit">查询检查</button>
        <button type="button" @click="reset">重置筛选</button>
      </fieldset>
    </form>
    <p>按北京时间的预约日期筛选，包含起止日期。</p>
    <p v-if="loading" role="status">正在读取设备状态…</p>
    <p v-else-if="error" class="error" role="alert">{{ error }}</p>
    <template v-else>
      <p role="status">{{ pending }} 项使用尚未验收</p>
      <label><input v-model="pendingOnly" type="checkbox" />只看未完成项</label>
      <p v-if="!visible.length">
        {{ pendingOnly ? '没有未完成项。' : '本实验室暂无设备。' }}
      </p>
      <article v-for="item in visible" :key="item.id" class="archive-equipment">
        <h4>{{ item.name }} · {{ item.code }}</h4>
        <p>
          {{ item.status === 'active' ? '设备正常' : '设备停用' }}
          <span v-if="item.laboratory_status === 'disabled'">
            · 实验室已关闭</span
          >
        </p>
        <p v-if="!item.checks.length">暂无符合条件的使用记录。</p>
        <ul v-else>
          <li v-for="check in item.checks" :key="check.reservation_id">
            <p>
              预约 #{{ check.reservation_id }} · {{ check.owner_name }} ·
              {{ check.booking_date }} ·
              <strong>{{ progressLabels[check.progress] }}</strong>
              <span v-if="check.review_status === 'rectification'">
                · 整改中</span
              >
            </p>
            <p>
              实际开始 {{ check.started_at
              }}<span v-if="check.ended_at">
                · 实际结束 {{ check.ended_at }}</span
              >
            </p>
            <button
              v-if="check.submitted_at"
              type="button"
              @click="emit('review', check.reservation_id)"
            >
              查看检查与验收
            </button>
          </li>
        </ul>
      </article>
    </template>
  </section>
</template>
