<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import type { AuthenticatedUser } from '../types/auth'
import type { FaultTarget } from '../types/faults'
import type { MyReservation } from '../types/resources'
import type { UsageRecord, UsageResource } from '../types/usage'
import FaultReportForm from './FaultReportForm.vue'
import FaultDetail from './FaultDetail.vue'

const props = defineProps<{
  reservation: MyReservation
  usage: UsageRecord
  resources: UsageResource[]
  user: AuthenticatedUser
}>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const selected = ref('')
const formBusy = ref(false)
const detailBusy = ref(false)
const busy = computed(() => formBusy.value || detailBusy.value)
watch(busy, (value) => emit('busy', value))
const targets = computed(() => {
  const isBookedResource = (item: FaultTarget) =>
    item.type === props.reservation.resource.type &&
    item.id === props.reservation.resource.id
  return [
    ...props.resources.filter(isBookedResource),
    ...props.resources.filter((item) => !isBookedResource(item)),
  ]
})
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
