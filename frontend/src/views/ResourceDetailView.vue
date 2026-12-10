<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  bookEquipment,
  bookLaboratory,
  rescheduleReservation,
  resourceDetail,
} from '../api/resources'
import type {
  MyReservation,
  Resource,
  ResourceDetail,
  ResourceSlot,
  ReservationParticipantInput,
} from '../types/resources'
import { selectSlot } from './slotSelection'
import type { SlotRange } from './slotSelection'
import ClassRosterImport from './ClassRosterImport.vue'

const props = defineProps<{
  resource: Pick<Resource, 'type' | 'id' | 'name'>
  canBookEquipment: boolean
  rescheduling?: MyReservation
}>()
const emit = defineEmits<{ close: []; rescheduled: [message: string] }>()
const detail = ref<ResourceDetail | null>(null)
const date = ref(props.rescheduling?.date || '')
const loading = ref(true)
const errorMessage = ref('')
const selectionError = ref('')
const selection = ref<SlotRange | null>(null)
const submitting = ref(false)
const bookingError = ref('')
const bookingSuccess = ref('')
const purpose = ref('')
const participants = ref<ReservationParticipantInput[]>([])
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
      props.rescheduling?.id,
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

function appendRoster(accounts: string[]) {
  const existing = new Set(
    participants.value
      .filter(({ role }) => role === 'student')
      .map(({ account }) => account.trim()),
  )
  for (const account of accounts)
    if (!existing.has(account))
      participants.value.push({ role: 'student', account })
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
  let rescheduled = false
  try {
    const interval = {
      date: detail.value.date,
      start_minute: detail.value.slots[selection.value.start].start_minute,
      end_minute: detail.value.slots[selection.value.end].end_minute,
    }
    if (props.rescheduling) {
      await rescheduleReservation(props.rescheduling.id, interval)
      rescheduled = true
      emit('rescheduled', `预约 #${props.rescheduling.id} 已改至 ${summary}。`)
      return
    }
    const receipt =
      props.resource.type === 'equipment'
        ? await bookEquipment({
            ...interval,
            equipment_id: detail.value.resource.id,
          })
        : await bookLaboratory({
            ...interval,
            laboratory_id: detail.value.resource.id,
            purpose: purpose.value.trim(),
            participants: participants.value.map((person) => ({
              role: person.role,
              account: person.account.trim(),
            })),
          })
    purpose.value = ''
    participants.value = []
    bookingSuccess.value = `预约已确认，编号 ${receipt.id}：${summary}。`
  } catch (error) {
    bookingError.value =
      error instanceof Error ? error.message : '预约提交失败，请刷新状态。'
  } finally {
    if (!rescheduled) await load()
    submitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="resource-detail" aria-labelledby="resource-detail-heading">
    <header>
      <h3 id="resource-detail-heading">
        {{ resource.name }} · {{ rescheduling ? '改约' : '详情与时段' }}
      </h3>
      <button type="button" :disabled="submitting" @click="emit('close')">
        {{ rescheduling ? '返回预约详情' : '关闭详情' }}
      </button>
    </header>
    <p v-if="rescheduling">
      原时段：{{ rescheduling.date }} {{ rescheduling.start_time }}—{{
        rescheduling.end_time
      }}（北京时间）
    </p>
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
          <dt>负责人</dt>
          <dd>{{ detail.resource.responsible_person || '未填写' }}</dd>
        </div>
        <template v-if="resource.type === 'equipment'">
          <div>
            <dt>型号</dt>
            <dd>{{ detail.resource.model || '未填写' }}</dd>
          </div>
          <div>
            <dt>购入日期</dt>
            <dd>{{ detail.resource.purchased_on || '未填写' }}</dd>
          </div>
          <div>
            <dt>验收日期</dt>
            <dd>{{ detail.resource.accepted_on || '未填写' }}</dd>
          </div>
        </template>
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
      <form
        v-if="selection && canBookEquipment"
        class="reservation-form"
        @submit.prevent="reserve"
      >
        <fieldset :disabled="submitting || date !== detail.date">
          <legend>
            {{
              rescheduling
                ? '选择新时段'
                : resource.type === 'laboratory'
                  ? '整室预约安排'
                  : '设备预约'
            }}
          </legend>
          <p>{{ chosen }}</p>
          <template v-if="!rescheduling && resource.type === 'laboratory'">
            <label
              >实验用途<textarea
                v-model="purpose"
                rows="2"
                required
                placeholder="说明实验内容或集体活动用途"
              />
            </label>
            <p>
              当前登录人是使用负责人，无需重复填写本人。负责人和参与者均须有实验室准入；实际操作设备时，各人还须具备相应资格。
            </p>
            <ClassRosterImport :lab-id="resource.id" @apply="appendRoster" />
            <div
              v-for="(person, index) in participants"
              :key="index"
              class="participant-row"
            >
              <label
                >参与者身份<select
                  v-model="person.role"
                  :aria-label="`参与者 ${index + 1} 身份`"
                >
                  <option value="student">学生</option>
                  <option value="teacher">教师</option>
                </select></label
              >
              <label
                >{{ person.role === 'student' ? '学生学号' : '教师账号'
                }}<input
                  v-model="person.account"
                  :aria-label="`参与者 ${index + 1} ${person.role === 'student' ? '学号' : '账号'}`"
                  required
                  autocomplete="off"
              /></label>
              <button
                type="button"
                :aria-label="`移除参与者 ${index + 1}`"
                @click="participants.splice(index, 1)"
              >
                移除
              </button>
            </div>
            <p v-if="!participants.length">
              未添加其他参与者；仅登记当前负责人。
            </p>
            <button
              type="button"
              @click="participants.push({ role: 'student', account: '' })"
            >
              添加参与者
            </button>
          </template>
          <button class="primary booking-submit" type="submit">
            {{
              submitting
                ? '正在提交…'
                : rescheduling
                  ? '确认改约'
                  : resource.type === 'laboratory'
                    ? '提交整室预约'
                    : '提交设备预约'
            }}
          </button>
        </fieldset>
      </form>
      <p class="selection-note">
        时段按当前开放与占用情况显示，实际预约还需核对人员准入、设备资格及最新占用。
      </p>
    </template>
  </section>
</template>
