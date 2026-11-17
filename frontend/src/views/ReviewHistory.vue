<script setup lang="ts">
import type { ReviewEvent } from '../types/acceptance'
import { reviewActionLabels } from './usageAcceptance'
defineProps<{ events: ReviewEvent[] }>()
</script>
<template>
  <details class="review-history">
    <summary>处理历史（{{ events.length }}）</summary>
    <p v-if="!events.length" class="muted">尚无验收或整改处理记录。</p>
    <ol v-else>
      <li v-for="event in events" :key="event.id">
        <p>
          <strong>{{ reviewActionLabels[event.action] }}</strong> ·
          {{ event.actor.name
          }}<small>{{ event.recorded_at }}（北京时间）</small>
        </p>
        <p v-if="event.details.opinion">意见：{{ event.details.opinion }}</p>
        <p v-if="event.details.result">处理结果：{{ event.details.result }}</p>
        <p v-if="event.details.assignee">
          责任人：{{ event.details.assignee.name }} ·
          {{ event.details.assignee.account }}
        </p>
        <p v-if="event.details.previous_assignee">
          原责任人：{{ event.details.previous_assignee.name }} ·
          {{ event.details.previous_assignee.account }}
        </p>
        <p v-if="event.details.previous_result">
          原处理结果：{{ event.details.previous_result }}
        </p>
        <ul v-if="event.details.issues">
          <li v-for="(issue, index) in event.details.issues" :key="index">
            {{ issue.description }} · 责任人 {{ issue.assignee.name }}
          </li>
        </ul>
      </li>
    </ol>
  </details>
</template>
