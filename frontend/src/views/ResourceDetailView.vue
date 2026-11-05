<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { bookEquipment, resourceDetail } from '../api/resources'
import type { Resource, ResourceDetail, ResourceSlot } from '../types/resources'
import { selectSlot } from './slotSelection'
import type { SlotRange } from './slotSelection'

const props = defineProps<{ resource: Resource; canBookEquipment: boolean }>()
const emit = defineEmits<{ close: [] }>()
const detail = ref<ResourceDetail | null>(null)
const date = ref('')
const loading = ref(true)
const errorMessage = ref('')
const selectionError = ref('')
const selection = ref<SlotRange | null>(null)
const submitting = ref(false)
const bookingError = ref('')
const bookingSuccess = ref('')
const labels: Record<ResourceSlot['status'], string> = {
  free: '空闲',
  occupied: '占用',
  not_open: '未开放',
  disabled: '停用',
}
const chosen = computed(() => {
  if (!detail.value || !selection.value) return ''
  const start = detail.value.slots[selection.value.start]
  const end = detail.value.slots[selection.value.end]
  return `${detail.value.date} ${start.start_time}—${end.end_time}（${end.end_minute - start.start_minute} 分钟）`
})

async function load() {
  loading.value = true
  errorMessage.value = ''
  selectionError.value = ''
  selection.value = null
  detail.value = null
  try {
    detail.value = await resourceDetail(
      props.resource.type,
      props.resource.id,
      date.value,
    )
    date.value = detail.value.date
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '资源详情加载失败。'
  } finally {
    loading.value = false
  }
}

function choose(index: number) {
  if (!detail.value) return
  const result = selectSlot(detail.value.slots, selection.value, index)
  selection.value = result.range
  selectionError.value = result.error
}

function clearSelection() {
  selection.value = null
  selectionError.value = ''
}

async function reserve() {
  if (
    !detail.value ||
    !selection.value ||
    submitting.value ||
    date.value !== detail.value.date
  )
    return
  submitting.value = true
  bookingError.value = ''
  bookingSuccess.value = ''
  const summary = chosen.value
  try {
    const receipt = await bookEquipment({
      equipment_id: detail.value.resource.id,
      date: detail.value.date,
      start_minute: detail.value.slots[selection.value.start].start_minute,
      end_minute: detail.value.slots[selection.value.end].end_minute,
    })
    bookingSuccess.value = `预约已确认，编号 ${receipt.id}：${summary}。`
  } catch (error) {
    bookingError.value =
      error instanceof Error ? error.message : '预约提交失败，请刷新状态。'
  } finally {
    await load()
    submitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="resource-detail" aria-labelledby="resource-detail-heading">
    <header>
      <h3 id="resource-detail-heading">{{ resource.name }} · 详情与时段</h3>
      <button type="button" :disabled="submitting" @click="emit('close')">
        关闭详情
      </button>
    </header>
    <form @submit.prevent="load">
      <label for="resource-date">查看日期（北京时间）</label>
      <input
        id="resource-date"
        v-model="date"
        type="date"
        :disabled="loading || submitting"
        @change="clearSelection"
        required
      />
      <button type="submit" :disabled="loading || submitting">
        {{ loading ? '加载中…' : '查看时段 / 刷新' }}
      </button>
    </form>
    <p v-if="bookingSuccess" class="success" role="status">
      {{ bookingSuccess }}
    </p>
    <p v-if="bookingError" class="error" role="alert">{{ bookingError }}</p>
    <p v-if="loading" role="status">正在读取使用条件和时段…</p>
    <p v-else-if="errorMessage" class="error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else-if="detail">
      <dl class="resource-facts">
        <div>
          <dt>编号</dt>
          <dd>{{ detail.resource.code }}</dd>
        </div>
        <div>
          <dt>所属实验室</dt>
          <dd>{{ detail.resource.laboratory.name }}</dd>
        </div>
        <div>
          <dt>地点</dt>
          <dd>{{ detail.resource.location || '未填写' }}</dd>
        </div>
        <div>
          <dt>用途</dt>
          <dd>{{ detail.resource.purpose || '未填写' }}</dd>
        </div>
        <div>
          <dt>实验室准入要求</dt>
          <dd>
            {{
              detail.conditions.laboratory_access || '须具备本实验室准入权限'
            }}
          </dd>
        </div>
        <div>
          <dt>设备资格要求</dt>
          <dd>
            {{
              detail.conditions.equipment_qualification || '无额外设备资格要求'
            }}
          </dd>
        </div>
      </dl>
      <p
        v-if="detail.slots[0]?.status === 'disabled'"
        class="error"
        role="status"
      >
        {{ detail.slots[0].reason }}
      </p>
      <p>
        每格 30 分钟。先选择开始时段，再选择结束时段；可选择单格或连续多格。
      </p>
      <p class="legend">
        空闲 · 占用 · 未开放 · 停用。已开始或已结束的时段不可选择。
      </p>
      <div class="slots" aria-label="当日资源时段">
        <button
          v-for="(slot, index) in detail.slots"
          :key="slot.start_minute"
          type="button"
          :class="[
            slot.status,
            {
              selected:
                selection && index >= selection.start && index <= selection.end,
            },
          ]"
          :disabled="!slot.selectable || submitting"
          :aria-pressed="
            Boolean(
              selection && index >= selection.start && index <= selection.end,
            )
          "
          :aria-label="`${slot.start_time} 至 ${slot.end_time}，${labels[slot.status]}${slot.reason ? '，' + slot.reason : ''}`"
          :title="slot.reason"
          @click="choose(index)"
        >
          <span>{{ slot.start_time }}—{{ slot.end_time }}</span>
          <small
            >{{ labels[slot.status]
            }}{{
              slot.status === 'free' && !slot.selectable ? ' · 已过期' : ''
            }}</small
          >
        </button>
      </div>
      <p v-if="selectionError" class="error" role="alert">
        {{ selectionError }}
      </p>
      <p v-if="chosen" role="status">已选：{{ chosen }}；尚未提交预约。</p>
      <button
        v-if="selection"
        type="button"
        :disabled="submitting"
        @click="clearSelection"
      >
        清除选择
      </button>
      <button
        v-if="selection && resource.type === 'equipment' && canBookEquipment"
        type="button"
        :disabled="submitting || date !== detail.date"
        @click="reserve"
      >
        {{ submitting ? '正在提交…' : '提交设备预约' }}
      </button>
      <p class="selection-note">
        时段按当前开放与占用情况显示，实际预约还需核对人员准入、设备资格及最新占用。
      </p>
    </template>
  </section>
</template>

<style scoped>
.resource-detail {
  margin-top: 24px;
  padding: 20px;
  border: 1px solid #94a3b8;
  border-radius: 8px;
  background: white;
}
header,
form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
header {
  justify-content: space-between;
}
h3 {
  margin: 0 0 12px;
}
input,
button {
  padding: 10px 12px;
  border: 1px solid #94a3b8;
  border-radius: 6px;
  font: inherit;
  background: white;
  color: inherit;
}
button {
  cursor: pointer;
}
.resource-facts {
  line-height: 1.7;
}
.resource-facts div {
  display: flex;
  gap: 12px;
  margin: 8px 0;
}
dt {
  flex: 0 0 130px;
  color: #475569;
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.slots {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px;
}
.slots button {
  min-height: 64px;
}
.slots small {
  display: block;
  margin-top: 4px;
}
.free {
  background: #f0fdf4;
  color: #166534;
}
.occupied {
  background: #fffbeb;
  color: #92400e;
}
.not_open {
  background: #f1f5f9;
  color: #475569;
}
.disabled {
  background: #fef2f2;
  color: #991b1b;
}
.slots button:disabled {
  cursor: not-allowed;
}
.slots button.selected {
  outline: 3px solid #1e40af;
  outline-offset: -3px;
  background: #dbeafe;
  color: #1e3a8a;
}
.legend,
.selection-note {
  color: #475569;
  line-height: 1.6;
}
.error {
  color: #b91c1c;
}
.success {
  color: #166534;
}
@media (max-width: 520px) {
  .resource-detail {
    padding: 12px;
  }
  .resource-facts div {
    display: block;
  }
}
</style>
