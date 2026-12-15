<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { loadEquipmentChecks } from '../api/handover'
import type { EquipmentCheckOverview } from '../types/usage'

const props = defineProps<{ labId: string }>()
const emit = defineEmits<{ review: [reservationId: string] }>()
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
  loading.value = true
  error.value = ''
  try {
    equipment.value = (await loadEquipmentChecks(props.labId)).equipment
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '设备检查总览读取失败。'
  } finally {
    loading.value = false
  }
}
onMounted(refresh)
</script>

<template>
  <section class="handover-section" aria-labelledby="equipment-checks-title">
    <header class="handover-header">
      <div>
        <h3 id="equipment-checks-title">设备状态与结束检查</h3>
        <p>检查记录按实际开始时间倒序显示 · 北京时间</p>
      </div>
      <button :disabled="loading" @click="refresh">刷新设备状态</button>
    </header>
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
        <p v-if="!item.checks.length">暂无相关使用记录。</p>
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
