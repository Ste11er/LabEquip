<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  assignedRectifications,
  submitRectificationResult,
} from '../api/acceptance'
import type { AssignedRectification } from '../types/acceptance'
import {
  rectificationResult,
  rectificationStatusLabels,
} from './usageAcceptance'
import { usageStatusLabels } from './usageHandover'
import ReviewHistory from './ReviewHistory.vue'
const tasks = ref<AssignedRectification[]>([])
const drafts = ref<Record<string, string>>({})
const loading = ref(false)
const saving = ref('')
const error = ref('')
const notice = ref('')
const needsRead = ref(true)
async function refresh() {
  loading.value = true
  error.value = ''
  notice.value = ''
  needsRead.value = true
  try {
    tasks.value = await assignedRectifications()
    needsRead.value = false
  } catch (cause) {
    tasks.value = []
    error.value = cause instanceof Error ? cause.message : '整改任务读取失败。'
  } finally {
    loading.value = false
  }
}
async function submit(task: AssignedRectification) {
  if (
    saving.value ||
    loading.value ||
    needsRead.value ||
    task.rectification.status !== 'assigned' ||
    task.usage_status !== 'rectification'
  )
    return
  let result
  try {
    result = rectificationResult(drafts.value[task.rectification.id] || '')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请填写处理结果。'
    return
  }
  saving.value = task.rectification.id
  error.value = ''
  notice.value = ''
  try {
    const receipt = await submitRectificationResult(
      task.rectification.id,
      task.review_revision,
      result,
    )
    task.rectification = receipt.rectification
    for (const item of tasks.value.filter(
      (item) => item.reservation_id === task.reservation_id,
    )) {
      item.review_revision = receipt.review_revision
      item.usage_status = receipt.usage_status
    }
    drafts.value[task.rectification.id] = ''
    notice.value = receipt.message
    try {
      tasks.value = await assignedRectifications()
    } catch {
      needsRead.value = true
      notice.value += ' 任务列表暂时无法刷新，请先读取整改任务。'
    }
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '结果提交失败，请读取原记录。'
    try {
      tasks.value = await assignedRectifications()
      needsRead.value = false
      notice.value = '已读取当前任务状态，请核对处理结果。'
    } catch {
      needsRead.value = true
      error.value += ' 暂时无法核对结果，请先读取整改任务。'
    }
  } finally {
    saving.value = ''
  }
}
onMounted(refresh)
</script>
<template>
  <section class="my-rectifications" aria-labelledby="rectifications-heading">
    <header class="handover-header">
      <div>
        <h2 id="rectifications-heading">我的整改</h2>
        <p class="muted">分派给本人的处理任务 · 北京时间</p>
      </div>
      <button :disabled="loading || !!saving" @click="refresh">
        读取整改任务
      </button>
    </header>
    <p v-if="loading" role="status">正在读取整改任务…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="!loading && !error && !tasks.length" class="muted">
      当前没有分派给你的整改任务。
    </p>
    <p v-if="needsRead && tasks.length" class="usage-blocked">
      请先读取整改任务，核对最新结果后再操作。
    </p>
    <article
      v-for="task in tasks"
      :key="task.rectification.id"
      class="review-issue"
    >
      <h3>整改 #{{ task.rectification.id }} · {{ task.resource_name }}</h3>
      <p>{{ task.rectification.description }}</p>
      <p>
        <strong>{{
          rectificationStatusLabels[task.rectification.status]
        }}</strong>
        · 交接{{ usageStatusLabels[task.usage_status] }} · 预约 #{{
          task.reservation_id
        }}
      </p>
      <small
        >分派人 {{ task.rectification.created_by.name }} · 创建
        {{ task.rectification.created_at }} · 更新
        {{ task.rectification.updated_at }}</small
      >
      <p v-if="task.rectification.result">
        已提交的处理结果：{{ task.rectification.result }}
      </p>
      <form
        v-if="
          task.rectification.status === 'assigned' &&
          task.usage_status === 'rectification'
        "
        class="handover-form"
        @submit.prevent="submit(task)"
      >
        <fieldset :disabled="!!saving || loading || needsRead">
          <legend>处理结果</legend>
          <label :for="`rectification-result-${task.rectification.id}`"
            >整改 #{{ task.rectification.id }} 的处理结果<textarea
              :id="`rectification-result-${task.rectification.id}`"
              v-model="drafts[task.rectification.id]"
              required
              maxlength="5000"
              rows="3"
              placeholder="填写实际处理情况及结果"
            /></label
          ><button class="primary" type="submit">
            {{
              saving === task.rectification.id
                ? '正在提交…'
                : `提交结果 #${task.rectification.id}`
            }}
          </button>
        </fieldset>
      </form>
      <p
        v-else-if="task.rectification.status === 'pending_review'"
        class="muted"
      >
        处理结果已提交，等待管理员复查。
      </p>
      <p v-else-if="task.rectification.resolved_at" class="success">
        已于 {{ task.rectification.resolved_at }} 复查通过。
      </p>
      <ReviewHistory :events="task.history" />
    </article>
  </section>
</template>
