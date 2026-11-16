<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import {
  loadHandover,
  submitHandover,
  uploadUsagePhoto,
  usagePhotoUrl,
} from '../api/handover'
import type { CheckAnswer, HandoverOverview, UsageRecord } from '../types/usage'
import {
  blankAnswers,
  handoverInput,
  photoInput,
  usageStatusLabels,
} from './usageHandover'
import { shanghaiDateTime } from './usageRegistration'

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
const saved = computed(() => data.value?.usage.end_checks)
const submitted = computed(() => data.value?.usage.status !== 'in_progress')
const savedPhotos = computed(
  () =>
    data.value?.attachments.filter((photo) =>
      saved.value?.attachment_ids.includes(photo.id),
    ) || [],
)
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
  busy.value = true
  emit('busy', true)
  try {
    const result = await submitHandover(props.reservationId, input)
    data.value.usage = result.usage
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
      <article
        v-if="submitted"
        class="handover-receipt"
        aria-label="已保存的结束检查"
      >
        <p class="handover-status">
          <strong>{{ usageStatusLabels[data.usage.status] }}</strong>
        </p>
        <p v-if="data.usage.status === 'pending_acceptance'" class="muted">
          结束记录已保存，等待管理员验收。
        </p>
        <dl class="handover-facts">
          <div>
            <dt>实际结束</dt>
            <dd>{{ data.usage.ended_at || '未记录' }}</dd>
          </div>
          <div>
            <dt>提交时间</dt>
            <dd>{{ data.usage.submitted_at || '未记录' }}</dd>
          </div>
          <div>
            <dt>提交人</dt>
            <dd>{{ data.usage.submitted_by?.name || '未记录' }}</dd>
          </div>
        </dl>
        <template v-if="saved">
          <dl class="handover-facts">
            <div>
              <dt>设备状况</dt>
              <dd>{{ saved.equipment_condition }}</dd>
            </div>
            <div>
              <dt>环境恢复</dt>
              <dd>{{ saved.environment_restoration }}</dd>
            </div>
            <div>
              <dt>异常说明</dt>
              <dd>{{ saved.anomalies }}</dd>
            </div>
            <div>
              <dt>物品交接</dt>
              <dd>{{ saved.item_handover || '未填写' }}</dd>
            </div>
          </dl>
          <h5>本次提交的检查内容</h5>
          <p class="muted">
            保存时的检查要求 · 版本 {{ saved.checklist_revision }}
          </p>
          <p v-if="!saved.checks.length" class="muted">本次没有附加检查项。</p>
          <dl class="handover-facts">
            <div v-for="item in saved.checks" :key="item.id">
              <dt>
                {{ item.label
                }}<small
                  >{{ item.required ? '必填' : '选填'
                  }}{{ item.photo_required ? ' · 须附照片' : '' }}</small
                >
              </dt>
              <dd>
                {{
                  item.value === null
                    ? '未填写'
                    : item.value === true
                      ? '是'
                      : item.value === false
                        ? '否'
                        : item.value
                }}
                <ul v-if="item.attachment_ids.length">
                  <li v-for="id in item.attachment_ids" :key="id">
                    <a
                      :href="usagePhotoUrl(id)"
                      target="_blank"
                      rel="noopener"
                      >{{
                        data.attachments.find((photo) => photo.id === id)
                          ?.name || '查看检查照片'
                      }}</a
                    >
                  </li>
                </ul>
              </dd>
            </div>
          </dl>
          <div
            v-if="savedPhotos.length"
            class="handover-photos"
            aria-label="已提交照片"
          >
            <a
              v-for="photo in savedPhotos"
              :key="photo.id"
              :href="usagePhotoUrl(photo.id)"
              target="_blank"
              rel="noopener"
              ><img
                :src="usagePhotoUrl(photo.id)"
                :alt="photo.name"
                loading="lazy"
              /><span>{{ photo.name }}</span></a
            >
          </div>
        </template>
      </article>
      <form v-else class="handover-form" @submit.prevent="submit">
        <fieldset :disabled="busy">
          <legend>归还情况</legend>
          <label for="handover-ended"
            >实际结束时间（北京时间）<input
              id="handover-ended"
              v-model="form.endedAt"
              type="datetime-local"
              step="1"
              required
              :min="data.usage.started_at.replace(' ', 'T')"
              :max="shanghaiDateTime(now)"
          /></label>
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
        <p class="muted">
          提交后进入待验收。本次填写的检查内容和照片将保存在使用记录中。
        </p>
        <button class="primary" type="submit" :disabled="busy">
          {{ busy ? '正在处理…' : '提交结束检查' }}
        </button>
      </form>
    </template>
  </section>
</template>
