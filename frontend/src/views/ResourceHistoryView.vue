<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { HandoverRequestError } from '../api/handover'
import { operatingHistory } from '../api/history'
import type { AdministratorOption, EquipmentArchive } from '../types/archives'
import type { HistoryEvent, HistoryFilters } from '../types/history'
import {
  historyAction,
  historyFacts,
  historyPerson,
  relatedRecords,
} from './resourceHistory'

const props = defineProps<{
  labId: string
  equipment: EquipmentArchive[]
  administrators: AdministratorOption[]
}>()
const emptyFilters: HistoryFilters = { equipmentId: '', from: '', to: '' }
const filters = reactive({ ...emptyFilters })
let appliedFilters = { ...emptyFilters }
const events = ref<HistoryEvent[] | null>(null)
const nextOffset = ref<number | null>(null)
const loading = ref(false)
const errorMessage = ref('')

async function load(offset = 0) {
  if (loading.value) return
  errorMessage.value = ''
  if (!offset) {
    if (filters.from && filters.to && filters.from > filters.to) {
      errorMessage.value = '起始日期须早于或等于截止日期。'
      return
    }
    appliedFilters = { ...filters }
    events.value = null
    nextOffset.value = null
  }
  loading.value = true
  try {
    const page = await operatingHistory(props.labId, appliedFilters, offset)
    const previous = events.value ?? []
    const shown = new Set(previous.map((event) => event.id))
    events.value = [
      ...previous,
      ...page.events.filter((event) => !shown.has(event.id)),
    ]
    nextOffset.value = page.next_offset
  } catch (error) {
    if (
      error instanceof HandoverRequestError &&
      [401, 403, 404].includes(error.status ?? 0)
    ) {
      events.value = null
      nextOffset.value = null
    }
    errorMessage.value =
      error instanceof Error ? error.message : '读取运行历史失败。'
  } finally {
    loading.value = false
  }
}

function reset() {
  Object.assign(filters, emptyFilters)
  void load()
}

onMounted(() => load())
</script>

<template>
  <section class="operating-history" aria-labelledby="operating-history-title">
    <h3 id="operating-history-title">运行历史</h3>
    <form class="schedule-filters" @submit.prevent="load()">
      <fieldset :disabled="loading">
        <label class="history-resource-filter">
          资源
          <select v-model="filters.equipmentId">
            <option value="">全部资源</option>
            <option v-for="item in equipment" :key="item.id" :value="item.id">
              {{ item.name }} · {{ item.code }}
            </option>
          </select>
        </label>
        <label>起始日期<input v-model="filters.from" type="date" /></label>
        <label>截止日期<input v-model="filters.to" type="date" /></label>
        <div class="history-query-actions">
          <button class="primary" type="submit">查询历史</button>
          <button type="button" @click="reset">重置筛选</button>
        </div>
      </fieldset>
    </form>
    <p class="history-meta">
      按北京时间的事件日期筛选，包含起止日期。按设备查询时也显示实验室级记录。
    </p>
    <p v-if="errorMessage" role="alert" class="error">{{ errorMessage }}</p>
    <p v-if="loading" role="status">正在读取运行历史…</p>
    <template v-if="events">
      <p v-if="!events.length" role="status">未找到符合条件的运行记录。</p>
      <template v-else>
        <p class="history-meta history-count" role="status">
          已加载 {{ events.length }} 条 · 按事件时间倒序
        </p>
        <ol class="history-timeline" aria-label="运行时间线">
          <li v-for="event in events" :key="event.id">
            <details class="history-event">
              <summary>
                <time
                  :datetime="`${event.occurred_at.replace(' ', 'T')}+08:00`"
                  >{{ event.occurred_at }}</time
                >
                <strong>{{ historyAction(event) }}</strong>
                <span class="history-resource"
                  >{{ event.resource.name }}
                  <small>{{ event.resource.code }}</small></span
                >
                <span class="history-actor">{{
                  historyPerson(event.actor)
                }}</span>
                <span
                  v-if="relatedRecords(event).length"
                  class="history-related"
                  >{{ relatedRecords(event).join(' · ') }}</span
                >
              </summary>
              <dl class="history-facts">
                <div
                  v-for="(fact, index) in historyFacts(event, administrators)"
                  :key="index"
                >
                  <dt>{{ fact.label }}</dt>
                  <dd>{{ fact.value }}</dd>
                </div>
              </dl>
            </details>
          </li>
        </ol>
        <button
          v-if="nextOffset !== null"
          :disabled="loading"
          type="button"
          @click="load(nextOffset)"
        >
          加载更早记录
        </button>
      </template>
    </template>
  </section>
</template>

<style scoped>
.operating-history {
  padding: 24px 0;
}
h3 {
  margin: 0 0 18px;
}
.schedule-filters .history-resource-filter {
  flex: 2 1 220px;
}
.history-query-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.history-meta,
time,
.history-resource small,
.history-actor {
  color: #536471;
  font-size: 0.875rem;
}
.history-count {
  margin-top: 26px;
}
.history-timeline {
  list-style: none;
  padding: 0;
  margin: 12px 0 20px;
}
.history-timeline > li + li {
  margin-top: 8px;
}
.history-event {
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow-wrap: anywhere;
}
.history-event summary {
  display: grid;
  grid-template-columns:
    10.6rem minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1.2fr)
    10px;
  align-items: baseline;
  gap: 5px 14px;
  padding: 13px 16px;
  cursor: pointer;
}
.history-event summary::after {
  content: '';
  grid-area: 1 / 5;
  align-self: center;
  width: 6px;
  height: 6px;
  border-right: 1px solid currentColor;
  border-bottom: 1px solid currentColor;
  transform: rotate(45deg);
}
.history-event[open] summary::after {
  transform: rotate(225deg);
}
.history-event summary::-webkit-details-marker {
  display: none;
}
time {
  font-variant-numeric: tabular-nums;
}
.history-related {
  grid-column: 2 / 5;
  font-size: 0.8125rem;
  color: #175676;
}
.history-facts {
  margin: 0 16px;
  padding: 12px 0;
  border-top: 1px solid var(--line);
}
.history-facts > div {
  display: grid;
  grid-template-columns: minmax(100px, 22%) 1fr;
  gap: 10px;
  margin: 6px 0;
}
.history-facts dt {
  color: #536471;
}
.history-facts dd {
  margin: 0;
  white-space: pre-wrap;
}
@media (max-width: 990px) {
  .history-event summary {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 10px;
  }
  .history-event summary::after {
    grid-area: 1 / 3;
  }
  .history-related {
    grid-column: 1 / 3;
  }
}
@media (max-width: 520px) {
  .history-event summary {
    grid-template-columns: minmax(0, 1fr) 10px;
  }
  .history-event summary::after {
    grid-area: 1 / 2;
  }
  .history-related {
    grid-column: 1;
  }
}
</style>
