<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { registerUsage, reservationUsage } from '../api/resources'
import type { AuthenticatedUser } from '../types/auth'
import type { MyReservation } from '../types/resources'
import type {
  UsageInput,
  UsagePerson,
  UsageRecord,
  UsageResource,
} from '../types/usage'
import {
  personKey,
  shanghaiDateTime,
  usageBlockReason,
  usageInput,
} from './usageRegistration'
import type { OperatorChoice } from './usageRegistration'
import UsageHandover from './UsageHandover.vue'
import UsageFaults from './UsageFaults.vue'
import { usageStatusLabel } from './usageHandover'

const props = defineProps<{
  reservation: MyReservation
  user: AuthenticatedUser
}>()
const emit = defineEmits<{ registered: []; busy: [value: boolean] }>()
const loading = ref(true)
const submitting = ref(false)
const loadError = ref('')
const submitError = ref('')
const notice = ref('')
const record = ref<UsageRecord | null>(null)
const resources = ref<UsageResource[]>([])
const startDialog = ref<HTMLDialogElement | null>(null)
const pendingStart = ref<UsageInput | null>(null)
const present = ref<string[]>([])
const operatorRows = ref<OperatorChoice[]>([])
const startedAt = ref(shanghaiDateTime())
const now = ref(Date.now())
const owner = computed<UsagePerson>(() => ({
  id: props.user.id,
  role: props.user.role === 'student' ? 'student' : 'teacher',
  account:
    props.user.role === 'student' ? props.user.campus_id : props.user.account,
  name: props.user.name,
}))
const participants = computed(() =>
  (props.reservation.participants || []).filter(
    (person) => personKey(person) !== personKey(owner.value),
  ),
)
const attendees = computed(() => [
  owner.value,
  ...participants.value.filter((person) =>
    present.value.includes(personKey(person)),
  ),
])
const equipment = computed(() =>
  resources.value.filter(
    (resource) =>
      resource.type === 'equipment' &&
      (props.reservation.resource.type === 'laboratory' ||
        resource.id === props.reservation.resource.id),
  ),
)
const blocked = computed(() =>
  usageBlockReason(props.reservation, resources.value, now.value),
)
const maximumTime = computed(() => shanghaiDateTime(now.value))
let timer: ReturnType<typeof setInterval> | undefined

watch(present, () => {
  const keys = new Set(attendees.value.map(personKey))
  operatorRows.value.forEach((row) => {
    if (!keys.has(row.personKey)) row.personKey = ''
  })
})

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const context = await reservationUsage(props.reservation.id)
    record.value = context.usage
    resources.value = context.resources
    if (!record.value) {
      if (props.reservation.resource.type === 'equipment') {
        operatorRows.value = [
          {
            equipmentId: props.reservation.resource.id,
            personKey: personKey(owner.value),
          },
        ]
      }
    } else {
      emit('registered')
    }
    now.value = Date.now()
  } catch (error) {
    loadError.value =
      error instanceof Error ? error.message : '登记信息读取失败，请重试。'
  } finally {
    loading.value = false
  }
}

async function previewStart() {
  if (submitting.value || blocked.value || record.value) return
  submitError.value = ''
  notice.value = ''
  try {
    pendingStart.value = usageInput(
      props.reservation,
      startedAt.value,
      attendees.value,
      operatorRows.value,
      equipment.value,
    )
  } catch (error) {
    submitError.value =
      error instanceof Error ? error.message : '请检查登记信息。'
    return
  }
  await nextTick()
  startDialog.value?.showModal()
}

async function confirmStart() {
  if (!pendingStart.value || submitting.value) return
  const input = pendingStart.value
  startDialog.value?.close()
  if (blocked.value || record.value) return
  submitting.value = true
  emit('busy', true)
  try {
    const receipt = await registerUsage(props.reservation.id, {
      ...input,
      confirmed: true,
    })
    record.value = receipt.usage
    notice.value = receipt.message
    emit('registered')
  } catch (error) {
    submitError.value =
      error instanceof Error
        ? error.message
        : '登记失败，请读取登记记录确认结果。'
    try {
      const context = await reservationUsage(props.reservation.id)
      record.value = context.usage
      resources.value = context.resources
      if (record.value) {
        submitError.value = ''
        notice.value = '已读取到这项预约的使用登记，请核对记录。'
        emit('registered')
      }
    } catch {
      loadError.value = '暂时无法核对登记结果，请点击“读取登记记录”后再操作。'
    }
  } finally {
    submitting.value = false
    emit('busy', false)
  }
}

onMounted(() => {
  load()
  timer = setInterval(() => {
    now.value = Date.now()
  }, 1000)
})
onUnmounted(() => {
  clearInterval(timer)
  emit('busy', false)
})
</script>

<template>
  <section class="usage-registration" aria-labelledby="usage-heading">
    <dialog
      ref="startDialog"
      class="cancel-dialog"
      aria-labelledby="usage-confirm-title"
      @close="pendingStart = null"
    >
      <template v-if="pendingStart">
        <h4 id="usage-confirm-title">确认开始使用</h4>
        <p>
          <strong
            >{{ reservation.resource.name }} ·
            {{ reservation.resource.code }}</strong
          >
        </p>
        <p>
          预约时段：{{ reservation.date }} {{ reservation.start_time }}—{{
            reservation.end_time
          }}（北京时间）
        </p>
        <p>实际开始：{{ pendingStart.started_at }}</p>
        <p>
          到场人员：{{
            attendees
              .map((person) => person.name + '（' + person.account + '）')
              .join('、')
          }}
        </p>
        <ul v-if="pendingStart.operators.length">
          <li
            v-for="operator in pendingStart.operators"
            :key="`${operator.equipment_id}:${personKey(operator)}`"
          >
            {{
              equipment.find((device) => device.id === operator.equipment_id)
                ?.name
            }}
            ·
            {{
              equipment.find((device) => device.id === operator.equipment_id)
                ?.code
            }}
            ·
            {{
              attendees.find(
                (person) => personKey(person) === personKey(operator),
              )?.name
            }}
          </li>
        </ul>
        <p v-else>本次仅登记到场。</p>
        <form method="dialog">
          <button type="submit" autofocus>返回修改</button>
          <button type="button" class="primary" @click="confirmStart">
            确认并登记
          </button>
        </form>
      </template>
    </dialog>
    <header>
      <div>
        <h4 id="usage-heading">到场与开始使用</h4>
        <p class="muted">登记时间均为北京时间</p>
      </div>
      <button type="button" :disabled="loading || submitting" @click="load">
        读取登记记录
      </button>
    </header>
    <p v-if="loading" role="status">正在读取登记信息…</p>
    <p v-if="loadError" class="error" role="alert">{{ loadError }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <template v-if="record">
      <div class="usage-receipt" aria-label="已保存的使用登记">
        <p class="success">
          <strong>已登记开始使用 · 记录 #{{ record.id }}</strong>
        </p>
        <p>使用状态：{{ usageStatusLabel(record) }}</p>
        <dl>
          <div>
            <dt>实际开始</dt>
            <dd>{{ record.started_at }}</dd>
          </div>
          <div>
            <dt>登记时间</dt>
            <dd>{{ record.recorded_at || '未记录' }}</dd>
          </div>
          <div>
            <dt>登记人</dt>
            <dd>{{ record.recorded_by?.name || '未记录' }}</dd>
          </div>
        </dl>
        <h5>到场人员</h5>
        <ul v-if="record.participants.length">
          <li v-for="person in record.participants" :key="personKey(person)">
            {{ person.name }} ·
            {{ person.role === 'student' ? '学生' : '教师' }} ·
            {{ person.account }}
          </li>
        </ul>
        <p v-else class="muted">到场人员未记录。</p>
        <h5>设备与实际操作者</h5>
        <ul v-if="record.operators.length">
          <li
            v-for="operator in record.operators"
            :key="`${operator.equipment_id}:${personKey(operator)}`"
          >
            {{ operator.equipment_name }}（{{ operator.equipment_code }}） ·
            {{ operator.name }} · {{ operator.account }}
          </li>
        </ul>
        <p v-else class="muted">本次未登记设备操作。</p>
      </div>
      <UsageHandover
        :reservation-id="reservation.id"
        @updated="record = $event"
        @busy="emit('busy', $event)"
      />
      <UsageFaults
        :key="reservation.id"
        :reservation="reservation"
        :usage="record"
        :resources="resources"
        :user="user"
        @busy="emit('busy', $event)"
      />
    </template>
    <template v-else-if="!loading && !loadError">
      <p v-if="blocked" class="usage-blocked" role="status">{{ blocked }}</p>
      <form v-else class="usage-form" @submit.prevent="previewStart">
        <fieldset :disabled="submitting">
          <legend>实际到场信息</legend>
          <label for="usage-started-at"
            >实际开始时间（北京时间）
            <input
              id="usage-started-at"
              v-model="startedAt"
              type="datetime-local"
              step="1"
              required
              :min="`${reservation.date}T${reservation.start_time}:00`"
              :max="maximumTime"
            />
          </label>
          <div class="attendance-options" aria-label="选择到场人员">
            <p>
              <strong>{{ owner.name }}</strong> · 负责人已到场 ·
              {{ owner.account }}
            </p>
            <label
              v-for="person in participants"
              :key="personKey(person)"
              class="attendance-choice"
            >
              <input
                v-model="present"
                type="checkbox"
                :value="personKey(person)"
              />
              <span
                >{{ person.name }} ·
                {{ person.role === 'student' ? '学生' : '教师' }} ·
                {{ person.account }}</span
              >
            </label>
            <p v-if="!participants.length" class="muted">
              这项预约没有其他登记参与者。
            </p>
          </div>
          <div class="usage-operators">
            <h5>设备与实际操作者</h5>
            <p class="muted">
              为本次使用的设备登记操作者。每位操作者须具备自己的设备或类别资格。
            </p>
            <template v-if="reservation.resource.type === 'equipment'">
              <p>
                {{ reservation.resource.name }} · {{ owner.name }}（负责人）
              </p>
            </template>
            <template v-else>
              <div
                v-for="(row, index) in operatorRows"
                :key="index"
                class="usage-operator-row"
              >
                <label :for="`usage-equipment-${index}`"
                  >设备
                  <select
                    :id="`usage-equipment-${index}`"
                    v-model="row.equipmentId"
                    required
                  >
                    <option value="" disabled>选择使用设备</option>
                    <option
                      v-for="device in equipment"
                      :key="device.id"
                      :value="device.id"
                    >
                      {{ device.name }} · {{ device.code }}
                    </option>
                  </select>
                </label>
                <label :for="`usage-person-${index}`"
                  >实际操作者
                  <select
                    :id="`usage-person-${index}`"
                    v-model="row.personKey"
                    required
                  >
                    <option value="" disabled>选择已到场人员</option>
                    <option
                      v-for="person in attendees"
                      :key="personKey(person)"
                      :value="personKey(person)"
                    >
                      {{ person.name }} ·
                      {{ person.role === 'student' ? '学生' : '教师' }} ·
                      {{ person.account }}
                    </option>
                  </select>
                </label>
                <button
                  type="button"
                  :aria-label="`移除第 ${index + 1} 项设备操作`"
                  @click="operatorRows.splice(index, 1)"
                >
                  移除
                </button>
              </div>
              <button
                type="button"
                :disabled="!equipment.length"
                @click="operatorRows.push({ equipmentId: '', personKey: '' })"
              >
                添加设备操作者
              </button>
              <p v-if="!operatorRows.length" class="muted">
                当前仅登记人员到场。
              </p>
            </template>
          </div>
          <p v-if="submitError" class="error" role="alert">{{ submitError }}</p>
          <button class="primary" type="submit" :disabled="submitting">
            {{ submitting ? '正在登记…' : '核对开始使用信息' }}
          </button>
        </fieldset>
      </form>
    </template>
  </section>
</template>
