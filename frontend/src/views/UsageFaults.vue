<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { searchResources } from '../api/resources'
import type { AuthenticatedUser } from '../types/auth'
import type { FaultTarget } from '../types/faults'
import type { MyReservation } from '../types/resources'
import type { UsageRecord } from '../types/usage'
import FaultReportForm from './FaultReportForm.vue'
import FaultDetail from './FaultDetail.vue'

const props = defineProps<{
  reservation: MyReservation
  usage: UsageRecord
  user: AuthenticatedUser
}>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const targets = ref<FaultTarget[]>([])
const selected = ref('')
const loading = ref(false)
const formBusy = ref(false)
const detailBusy = ref(false)
const error = ref('')
const busy = computed(() => loading.value || formBusy.value || detailBusy.value)
watch(busy, (value) => emit('busy', value))
async function loadTargets() {
  loading.value = true
  error.value = ''
  try {
    const resources = await searchResources({
      laboratoryId: props.reservation.resource.laboratory.id,
      name: '',
    })
    const allowed = resources.filter(
      (item) =>
        item.type === 'laboratory' ||
        props.reservation.resource.type === 'laboratory' ||
        item.id === props.reservation.resource.id,
    )
    const isBookedResource = (item: FaultTarget) =>
      item.type === props.reservation.resource.type &&
      item.id === props.reservation.resource.id
    targets.value = [
      ...allowed.filter(isBookedResource),
      ...allowed.filter((item) => !isBookedResource(item)),
    ]
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '故障资源读取失败。'
    targets.value = []
  } finally {
    loading.value = false
  }
}
onMounted(loadTargets)
onUnmounted(() => emit('busy', false))
</script>
<template>
  <section class="usage-faults" aria-label="本次使用的故障与影响">
    <h4>故障与受影响记录</h4>
    <article
      v-for="impact in usage.fault_impacts || []"
      :key="impact.fault_id"
      class="usage-blocked"
    >
      <strong>受故障 #{{ impact.fault_id }} 影响，使用记录保留</strong>
      <p>
        {{
          impact.handling_note ||
          '请停止受影响操作并联系管理员，按现场安排处置。'
        }}
      </p>
      <small v-if="impact.handled_at"
        >{{ impact.handled_by?.name }} ·
        {{ impact.handled_at }}（北京时间）</small
      >
    </article>
    <details v-if="usage.status !== 'completed'">
      <summary>上报本次使用的故障</summary>
      <p v-if="loading" role="status">正在读取可上报资源…</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button v-if="error" :disabled="busy" @click="loadTargets">
        重新读取故障资源
      </button>
      <FaultReportForm
        v-if="targets.length"
        :targets="targets"
        :reservation-id="reservation.id"
        @created="selected = $event.id"
        @busy="formBusy = $event"
      />
    </details>
    <p class="muted">已上报故障可在“我的故障”中查看核实结果及照片。</p>
    <FaultDetail
      v-if="selected"
      :id="selected"
      :key="selected"
      :user="user"
      @busy="detailBusy = $event"
    />
  </section>
</template>
