<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { confirmIncomingHandover, loadIncomingHandovers } from '../api/handover'
import type { IncomingHandover } from '../types/usage'

const props = defineProps<{ reservationId: string }>()
const emit = defineEmits<{ received: [] }>()
const incoming = ref<IncomingHandover[]>([])
const error = ref('')
const notice = ref('')
const busy = ref(false)

async function load() {
  try {
    incoming.value = (await loadIncomingHandovers(props.reservationId)).incoming
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取接续交接。'
  }
}
async function confirm(sourceId: string) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await confirmIncomingHandover(props.reservationId, sourceId)
    notice.value = result.message
    emit('received')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '确认接收失败。'
  } finally {
    await load()
    busy.value = false
  }
}
onMounted(load)
</script>

<template>
  <section
    v-if="incoming.length || notice || error"
    class="handover-section"
    aria-label="接续交接"
  >
    <h4>接续交接</h4>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <article
      v-for="item in incoming"
      :key="item.reservation_id"
      class="handover-receipt"
    >
      <strong>{{ item.resource_name }} · {{ item.resource_code }}</strong>
      <p>
        {{ item.sender.name }}（{{ item.sender.account }}）在
        {{ item.sent_at }} 确认交出。
      </p>
      <p>实际结束 {{ item.ended_at }}（北京时间）</p>
      <p>设备状况：{{ item.equipment_condition }}</p>
      <p>异常说明：{{ item.anomalies }}</p>
      <p v-if="item.item_handover">物品交接：{{ item.item_handover }}</p>
      <button
        type="button"
        class="primary"
        :disabled="busy"
        @click="confirm(item.reservation_id)"
      >
        确认接收
      </button>
    </article>
  </section>
</template>
