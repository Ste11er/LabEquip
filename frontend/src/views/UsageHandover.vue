<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import {
  loadHandover,
  recordUsageEnd,
  refreshTransfer,
  submitHandover,
  uploadUsagePhoto,
  usagePhotoUrl,
} from '../api/handover'
import type {
  CheckAnswer,
  HandoverOverview,
  NextUsageReservation,
  UsageRecord,
} from '../types/usage'
import { blankAnswers, handoverInput, photoInput } from './usageHandover'
import { shanghaiDateTime } from './usageRegistration'
import EndCheckReceipt from './EndCheckReceipt.vue'
import UsageAcceptanceProgress from './UsageAcceptanceProgress.vue'

const props = defineProps<{ reservationId: string }>()
const emit = defineEmits<{
  updated: [record: UsageRecord]
  busy: [value: boolean]
}>()
const data = ref<HandoverOverview | null>(null)
const loading = ref(false)
const busy = ref(false)
const loadError = ref('')
const error = ref('')
const notice = ref('')
const answers = ref<CheckAnswer[]>([])
const selectedPhotos = ref<string[]>([])
const now = ref(Date.now())
const form = reactive({
  endedAt: shanghaiDateTime(),
  equipmentCondition: '',
  environmentRestoration: '',
  anomalies: '',
  itemHandover: '',
})
const submitted = computed(() => data.value?.usage.status !== 'in_progress')
const waitingForReceiver = computed(
  () => !submitted.value && !!data.value?.usage.handover,
)
const successorChanged = computed(() => {
  const transfer = data.value?.usage.handover
  const next = data.value?.next_reservation
  return (
    !!transfer &&
    (transfer.reservation_id !== next?.reservation_id ||
      transfer.starts_at !== next?.starts_at)
  )
})
function updateProgress(record: UsageRecord) {
  if (data.value) data.value.usage = record
  emit('updated', record)
}
let timer: ReturnType<typeof setInterval> | undefined

watch(selectedPhotos, (ids) => {
  for (const answer of answers.value)
    answer.attachment_ids = answer.attachment_ids.filter((id) =>
      ids.includes(id),
    )
})
function accept(result: HandoverOverview) {
  if (
    !data.value ||
    data.value.checklist.revision !== result.checklist.revision
  ) {
    if (data.value && result.usage.status === 'in_progress') {
      error.value = ''
      notice.value =
        '检查要求已更新，请按新要求重新填写实验室检查项。其他说明和已上传照片已保留。'
    }
    answers.value = blankAnswers(result.checklist)
  }
  data.value = result
  if (result.usage.ended_at)
    form.endedAt = result.usage.ended_at.replace(' ', 'T')
  selectedPhotos.value = selectedPhotos.value.filter((id) =>
    result.attachments.some((photo) => photo.id === id),
  )
  emit('updated', result.usage)
}
async function read() {
  loading.value = true
  loadError.value = ''
  try {
    accept(await loadHandover(props.reservationId))
  } catch (cause) {
    loadError.value =
      cause instanceof Error ? cause.message : '结束检查读取失败。'
  } finally {
    loading.value = false
  }
}
async function recover() {
  try {
    accept(await loadHandover(props.reservationId))
    loadError.value = ''
    if (submitted.value) {
      error.value = ''
      notice.value = '已读取到结束提交记录，请核对保存内容。'
    }
  } catch {
    loadError.value = '暂时无法核对操作结果，请先点击“读取结束记录”再操作。'
  }
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || !data.value || busy.value) return
  error.value = ''
  notice.value = ''
  busy.value = true
  emit('busy', true)
  try {
    const photo = await uploadUsagePhoto(
      props.reservationId,
      await photoInput(file),
    )
    data.value.attachments.push(photo)
    selectedPhotos.value.push(photo.id)
    notice.value = '照片已上传，请将它关联到相应检查项。'
  } catch (cause) {
    error.value =
      cause instanceof Error
        ? cause.message
        : '照片上传失败，请读取照片列表核对。'
    await recover()
  } finally {
    input.value = ''
    busy.value = false
    emit('busy', false)
  }
}
async function submit() {
  if (
    !data.value ||
    busy.value ||
    loading.value ||
    loadError.value ||
    submitted.value
  )
    return
  error.value = ''
  notice.value = ''
  let input
  try {
    input = handoverInput(
      data.value.usage,
      data.value.checklist,
      form,
      answers.value,
      selectedPhotos.value,
      data.value.attachments,
    )
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请检查填写内容。'
    return
  }
  const next = data.value.next_reservation
  if (next) {
    input.next_reservation_id = next.reservation_id
    input.next_starts_at = next.starts_at
  }
  await persist(() => submitHandover(props.reservationId, input))
}

async function persist(
  save: () => Promise<{
    usage: UsageRecord
    message: string
    next_reservation: NextUsageReservation | null
  }>,
) {
  if (!data.value || busy.value) return
  error.value = ''
  notice.value = ''
  busy.value = true
  emit('busy', true)
  try {
    const result = await save()
    data.value.usage = result.usage
    data.value.next_reservation = result.next_reservation
    if (result.usage.ended_at)
      form.endedAt = result.usage.ended_at.replace(' ', 'T')
    notice.value = result.message
    emit('updated', result.usage)
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '结束提交失败，请读取原记录。'
    await recover()
  } finally {
    busy.value = false
    emit('busy', false)
  }
}
function markEnded() {
  const endedAt =
    form.endedAt.length === 16 ? `${form.endedAt}:00` : form.endedAt
  return persist(() =>
    recordUsageEnd(props.reservationId, endedAt.replace('T', ' ')),
  )
}
onMounted(() => {
  void read()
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
  <section class="handover-section" aria-labelledby="handover-heading">
    <header class="handover-header">
      <div>
        <h4 id="handover-heading">结束检查与交接</h4>
        <p class="muted">按实际情况填写 · 北京时间</p>
      </div>
      <button type="button" :disabled="loading || busy" @click="read">
        读取结束记录
      </button>
    </header>
    <p v-if="loading" role="status">正在读取结束检查…</p>
    <p v-if="loadError" class="error" role="alert">{{ loadError }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <template v-if="data && !loading && !loadError">
      <EndCheckReceipt
        v-if="submitted || waitingForReceiver"
        :usage="data.usage"
        :attachments="data.attachments"
      />
      <form v-else class="handover-form" @submit.prevent="submit">
        <p v-if="data.next_reservation">
          接续预约 #{{ data.next_reservation.reservation_id }} ·
          {{ data.next_reservation.starts_at }}。 交接对象为
          {{ data.next_reservation.recipient.name }}（{{
            data.next_reservation.recipient.account
          }}）。 对方确认接收后，结束记录进入验收。
        </p>
        <p v-else>当前没有需要交接的接续预约，请完成结束检查。</p>
        <fieldset :disabled="busy">
          <legend>归还情况</legend>
          <label for="handover-ended"
            >实际结束时间（北京时间）<input
              id="handover-ended"
              v-model="form.endedAt"
              type="datetime-local"
              step="1"
              required
              :readonly="!!data.usage.ended_at"
              :min="data.usage.started_at.replace(' ', 'T')"
              :max="shanghaiDateTime(now)"
          /></label>
          <button v-if="!data.usage.ended_at" type="button" @click="markEnded">
            先登记实际结束时间
          </button>
          <p class="muted">
            开始于 {{ data.usage.started_at }}。超出预约时段按实际时间填写。
          </p>
          <label for="handover-equipment"
            >设备状况（必填）<textarea
              id="handover-equipment"
              v-model="form.equipmentCondition"
              required
              maxlength="5000"
              rows="2"
              placeholder="说明设备运行、归还时的状况"
            />
          </label>
          <label for="handover-environment"
            >环境恢复（必填）<textarea
              id="handover-environment"
              v-model="form.environmentRestoration"
              required
              maxlength="5000"
              rows="2"
              placeholder="说明台面、场地等恢复情况"
            />
          </label>
          <label for="handover-anomalies"
            >异常说明（必填，无异常请填“无”）<textarea
              id="handover-anomalies"
              v-model="form.anomalies"
              required
              maxlength="5000"
              rows="2"
            />
          </label>
          <label for="handover-items"
            >钥匙或物品交接（选填）<textarea
              id="handover-items"
              v-model="form.itemHandover"
              maxlength="5000"
              rows="2"
              placeholder="按本次使用需要填写"
            />
          </label>
        </fieldset>
        <fieldset :disabled="busy">
          <legend>照片</legend>
          <p class="muted">
            支持 PNG、JPEG，单张不超过 5 MiB，最多上传 20
            张。勾选本次提交的照片，再关联到相应检查项。
          </p>
          <label for="handover-photo"
            >上传检查照片<input
              id="handover-photo"
              type="file"
              accept="image/png,image/jpeg"
              :disabled="data.attachments.length >= 20"
              @change="upload"
          /></label>
          <p v-if="!data.attachments.length" class="muted">尚未上传照片。</p>
          <div v-else class="handover-photos">
            <article v-for="photo in data.attachments" :key="photo.id">
              <a :href="usagePhotoUrl(photo.id)" target="_blank" rel="noopener"
                ><img
                  :src="usagePhotoUrl(photo.id)"
                  :alt="photo.name"
                  loading="lazy"
              /></a>
              <label class="handover-choice"
                ><input
                  v-model="selectedPhotos"
                  type="checkbox"
                  :value="photo.id"
                /><span>提交 {{ photo.name }}</span></label
              >
              <small
                >{{ (photo.size / 1024).toFixed(0) }} KiB ·
                {{ photo.uploaded_at }}</small
              >
            </article>
          </div>
        </fieldset>
        <fieldset :disabled="busy">
          <legend>实验室检查要求</legend>
          <p class="muted">检查要求版本 {{ data.checklist.revision }}</p>
          <p v-if="!data.checklist.items.length" class="muted">
            本实验室暂无附加检查项，请完成上方归还情况。
          </p>
          <article
            v-for="(item, index) in data.checklist.items"
            :key="`${data.checklist.revision}:${item.id}`"
            class="handover-check"
          >
            <label :for="`handover-check-${index}`"
              >{{ item.label }}（{{ item.required ? '必填' : '选填' }}）
              <textarea
                v-if="item.kind === 'text'"
                :id="`handover-check-${index}`"
                :value="
                  typeof answers[index]!.value === 'string'
                    ? answers[index]!.value
                    : ''
                "
                @input="
                  answers[index]!.value = (
                    $event.target as HTMLTextAreaElement
                  ).value
                "
                :required="item.required"
                maxlength="5000"
                rows="2"
              />
              <select
                v-else
                :id="`handover-check-${index}`"
                v-model="answers[index]!.value"
                :required="item.required"
              >
                <option :value="null">请选择</option>
                <option :value="true">是</option>
                <option :value="false">否</option>
              </select>
            </label>
            <p v-if="item.photo_required" class="muted">须关联至少一张照片。</p>
            <div
              v-if="selectedPhotos.length"
              :aria-label="`${item.label}的关联照片`"
            >
              <label
                v-for="photo in data.attachments.filter((photo) =>
                  selectedPhotos.includes(photo.id),
                )"
                :key="photo.id"
                class="handover-choice"
                ><input
                  v-model="answers[index]!.attachment_ids"
                  type="checkbox"
                  :value="photo.id"
                /><span>关联 {{ photo.name }}</span></label
              >
            </div>
          </article>
        </fieldset>
        <button class="primary" type="submit" :disabled="busy">
          {{
            busy
              ? '正在处理…'
              : data.next_reservation
                ? '确认交出并发起交接'
                : '提交结束检查'
          }}
        </button>
      </form>
      <div v-if="waitingForReceiver">
        <p v-if="successorChanged">
          接续安排已变化。{{
            data.next_reservation
              ? `新接收人为 ${data.next_reservation.recipient.name}。`
              : '当前没有接收人，可将已保存的检查直接提交验收。'
          }}
        </p>
        <button
          v-if="successorChanged"
          :disabled="busy"
          type="button"
          @click="persist(() => refreshTransfer(reservationId))"
        >
          {{ data.next_reservation ? '确认更新交接对象' : '提交已保存的检查' }}
        </button>
        <p v-else>请接收人打开自己的接续预约并确认接收。</p>
      </div>
      <UsageAcceptanceProgress
        v-if="submitted"
        :reservation-id="reservationId"
        @updated="updateProgress"
      />
    </template>
  </section>
</template>
