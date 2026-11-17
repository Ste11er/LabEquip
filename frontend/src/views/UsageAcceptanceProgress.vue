<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { usageReview } from '../api/acceptance'
import type { ReviewDetail } from '../types/acceptance'
import type { UsageRecord } from '../types/usage'
import { usageStatusLabels } from './usageHandover'
import { rectificationStatusLabels } from './usageAcceptance'
import ReviewHistory from './ReviewHistory.vue'
const props = defineProps<{ reservationId: string }>()
const emit = defineEmits<{ updated: [record: UsageRecord] }>()
const detail = ref<ReviewDetail | null>(null)
const loading = ref(false)
const error = ref('')
async function read() {
  loading.value = true
  error.value = ''
  detail.value = null
  try {
    detail.value = await usageReview(props.reservationId)
    emit('updated', detail.value.review.usage)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '验收进展读取失败。'
  } finally {
    loading.value = false
  }
}
onMounted(read)
</script>
<template>
  <section class="acceptance-progress" aria-label="验收与整改进展">
    <header class="handover-header">
      <h4>验收与整改进展</h4>
      <button :disabled="loading" @click="read">读取验收进展</button>
    </header>
    <p v-if="loading" role="status">正在读取验收进展…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <template v-if="detail">
      <p>使用状态：{{ usageStatusLabels[detail.review.usage.status] }}</p>
      <p v-if="detail.review.usage.completed_at">
        交接完成于 {{ detail.review.usage.completed_at }} ·
        {{ detail.review.usage.completed_by?.name }}
      </p>
      <article
        v-for="issue in detail.review.rectifications"
        :key="issue.id"
        class="review-issue"
      >
        <h5>{{ issue.description }}</h5>
        <p>
          {{ rectificationStatusLabels[issue.status] }} · 责任人
          {{ issue.assignee.name }} · {{ issue.assignee.account }}
        </p>
        <p v-if="issue.result">处理结果：{{ issue.result }}</p>
        <p v-if="issue.resolved_at">复查通过：{{ issue.resolved_at }}</p>
      </article>
      <ReviewHistory :events="detail.review.history" />
    </template>
  </section>
</template>
