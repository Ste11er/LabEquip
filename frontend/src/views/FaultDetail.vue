<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  changeFaultStatus,
  faultPhotoUrl,
  loadFault,
  previewFault,
  recordFaultHandling,
  recordFaultRepair,
  reviewFaultRepair,
  uploadFaultPhoto,
  verifyFault,
} from '../api/faults'
import type { AuthenticatedUser } from '../types/auth'
import type {
  FaultPreview,
  FaultReport,
  RepairInput,
  RepairReviewInput,
} from '../types/faults'
import {
  faultActionLabels,
  faultClock,
  faultStatusLabels,
  faultText,
  faultVerification,
  isFaultReporter,
} from './resourceFaults'
import { photoInput, usageStatusLabels } from './usageHandover'
import FaultRepairPanel from './FaultRepairPanel.vue'

const props = defineProps<{
  id: string
  user: AuthenticatedUser
  labId?: string
}>()
const emit = defineEmits<{ updated: []; busy: [value: boolean] }>()
const fault = ref<FaultReport | null>(null)
const loading = ref(false)
const saving = ref(false)
const needsRead = ref(true)
const error = ref('')
const notice = ref('')
const decision = ref<'dismiss' | 'disable'>('dismiss')
const opinion = ref('')
const preview = ref<FaultPreview | null>(null)
const confirmed = ref(false)
const notes = ref<Record<string, string>>({})
const fileInput = ref<HTMLInputElement | null>(null)
const selectedFile = ref<File | null>(null)
const canManage = computed(
  () =>
    props.user.role === 'administrator' &&
    !!props.labId &&
    props.labId === fault.value?.laboratory_id,
)
const canUpload = computed(
  () =>
    fault.value?.status === 'reported' &&
    isFaultReporter(fault.value, props.user),
)
const busy = computed(() => loading.value || saving.value)
function clearPreview() {
  preview.value = null
  confirmed.value = false
}
async function read() {
  loading.value = true
  emit('busy', true)
  error.value = ''
  notice.value = ''
  needsRead.value = true
  clearPreview()
  try {
    fault.value = await loadFault(props.id)
    needsRead.value = false
  } catch (cause) {
    fault.value = null
    error.value = cause instanceof Error ? cause.message : '故障详情读取失败。'
  } finally {
    loading.value = false
    emit('busy', false)
  }
}
async function showImpact() {
  if (!canManage.value || busy.value || needsRead.value) return
  loading.value = true
  emit('busy', true)
  error.value = ''
  notice.value = ''
  clearPreview()
  try {
    const result = await previewFault(props.labId!, props.id)
    if (result.revision !== fault.value?.revision)
      fault.value = await loadFault(props.id)
    if (
      fault.value?.status !== 'reported' ||
      result.revision !== fault.value.revision
    )
      throw new Error('故障记录已更新，请重新读取并预览。')
    preview.value = result
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '停用影响读取失败。'
    try {
      fault.value = await loadFault(props.id)
    } catch {
      needsRead.value = true
      fault.value = null
    }
  } finally {
    loading.value = false
    emit('busy', false)
  }
}
async function persist(operation: () => Promise<FaultReport>, success: string) {
  if (busy.value || needsRead.value) return
  saving.value = true
  emit('busy', true)
  error.value = ''
  notice.value = ''
  clearPreview()
  try {
    fault.value = await operation()
    notice.value = success
    emit('updated')
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '操作结果暂无法确认。'
    try {
      fault.value = await loadFault(props.id)
      needsRead.value = false
      notice.value = '已读取最新故障详情，请核对处理结果后再操作。'
      emit('updated')
    } catch {
      needsRead.value = true
      fault.value = null
      error.value += ' 请先读取故障详情后再操作。'
    }
  } finally {
    saving.value = false
    emit('busy', false)
  }
}
function changeStatus(action: 'start' | 'archive') {
  const current = fault.value
  if (!current || !canManage.value) return
  if (
    action === 'archive' &&
    !window.confirm(`确认归档故障 #${current.id}？归档后仅可查看。`)
  )
    return
  void persist(
    () => changeFaultStatus(props.labId!, props.id, current.revision, action),
    action === 'start' ? '已开始处理，请在维修后登记结果。' : '故障已归档。',
  )
}
function recordRepair(input: RepairInput) {
  const current = fault.value
  if (!current || !canManage.value) return
  void persist(
    () => recordFaultRepair(props.labId!, props.id, current.revision, input),
    '维修结果已登记，等待复查。',
  )
}
function reviewRepair(input: RepairReviewInput) {
  const current = fault.value
  if (!current || !canManage.value) return
  void persist(
    () => reviewFaultRepair(props.labId!, props.id, current.revision, input),
    input.decision === 'pass' ? '复查通过，故障已解决。' : '已退回重新维修。',
  )
}
function verify() {
  if (!fault.value || !canManage.value || busy.value || needsRead.value) return
  try {
    const input = faultVerification(
      fault.value,
      decision.value,
      opinion.value,
      preview.value,
      confirmed.value,
    )
    void persist(
      () => verifyFault(props.labId!, props.id, input),
      input.decision === 'disable'
        ? '故障已核实，资源停用和预约处理已保存。'
        : '已记录核实不成立的结论，资源和预约保持原状态。',
    )
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '请核对核实意见和影响清单。'
  }
}
function handle(reservation: string) {
  if (!fault.value || !canManage.value || busy.value || needsRead.value) return
  try {
    const note = faultText(notes.value[reservation] || '', '处置情况')
    const revision = fault.value.revision
    void persist(
      () =>
        recordFaultHandling(
          props.labId!,
          props.id,
          revision,
          reservation,
          note,
        ),
      '现场处置情况已保存。',
    )
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请填写处置情况。'
  }
}
function selectFile(event: Event) {
  selectedFile.value = (event.target as HTMLInputElement).files?.[0] || null
}
async function upload() {
  if (!selectedFile.value || busy.value || needsRead.value || !canUpload.value)
    return
  try {
    const file = selectedFile.value
    await persist(
      async () => uploadFaultPhoto(props.id, await photoInput(file)),
      '故障照片已保存。',
    )
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '照片读取失败。'
  } finally {
    selectedFile.value = null
    if (fileInput.value) fileInput.value.value = ''
  }
}
onMounted(read)
onUnmounted(() => emit('busy', false))
</script>
<template>
  <section class="fault-detail review-detail" aria-label="故障详情">
    <header class="handover-header">
      <h4>故障 #{{ id }}</h4>
      <button :disabled="busy" @click="read">读取故障详情</button>
    </header>
    <p v-if="loading" role="status">正在读取故障信息…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <template v-if="fault && !needsRead">
      <article class="handover-receipt fault-receipt">
        <h5>
          {{ fault.resource.name }} · {{ faultStatusLabels[fault.status] }}
        </h5>
        <p>
          {{ fault.resource.type === 'laboratory' ? '实验室' : '设备' }} ·
          {{ fault.resource.code }}
        </p>
        <p>
          当前资源{{ fault.resource.status === 'active' ? '正常' : '停用' }} ·
          所属实验室{{
            fault.resource.laboratory_status === 'active' ? '正常' : '已关闭'
          }}
        </p>
        <p v-if="fault.reservation_id">关联预约 #{{ fault.reservation_id }}</p>
        <p class="fault-description">{{ fault.description }}</p>
        <p>上报人：{{ fault.reporter.name }} · {{ fault.reporter.account }}</p>
        <small>上报于 {{ fault.reported_at }}（北京时间）</small>
        <template v-if="fault.verified_at">
          <p>核实意见：{{ fault.verification_opinion }}</p>
          <small
            >{{ fault.verified_by?.name }} ·
            {{ fault.verified_at }}（北京时间）</small
          >
        </template>
      </article>
      <h5>故障照片（{{ fault.attachments.length }} / 20）</h5>
      <p v-if="!fault.attachments.length" class="muted">未附照片。</p>
      <div class="handover-photos">
        <article v-for="photo in fault.attachments" :key="photo.id">
          <a :href="faultPhotoUrl(photo.id)" target="_blank" rel="noopener"
            ><img :src="faultPhotoUrl(photo.id)" :alt="photo.name" />{{
              photo.name
            }}</a
          >
          <small
            >{{ Math.ceil(photo.size / 1024) }} KiB ·
            {{ photo.uploaded_at }}</small
          >
        </article>
      </div>
      <form v-if="canUpload" class="handover-form" @submit.prevent="upload">
        <fieldset :disabled="busy || fault.attachments.length >= 20">
          <legend>补充照片（选填）</legend>
          <label
            >故障照片（PNG／JPEG，单张不超过 5 MiB）<input
              ref="fileInput"
              type="file"
              accept="image/png,image/jpeg"
              @change="selectFile"
          /></label>
          <button type="submit" :disabled="!selectedFile">上传故障照片</button>
        </fieldset>
      </form>
      <form
        v-if="canManage && fault.status === 'reported'"
        class="handover-form review-main-form"
        @submit.prevent="verify"
      >
        <fieldset :disabled="busy">
          <legend>核实与资源处理</legend>
          <label
            >核实结论<select v-model="decision" @change="clearPreview">
              <option value="dismiss">故障不成立</option>
              <option value="disable">确认故障并停用</option>
            </select></label
          >
          <label
            >核实意见<textarea
              v-model="opinion"
              required
              maxlength="5000"
              rows="3"
            />
          </label>
          <template v-if="decision === 'disable'">
            <p>
              {{
                fault.resource.type === 'laboratory'
                  ? '关闭实验室将影响整室及全部室内设备预约，设备自身状态分别保留。'
                  : '停用该设备将影响对应设备及本室整室预约，同室其他正常设备的单台预约保留。'
              }}
            </p>
            <button type="button" @click="showImpact">预览停用影响</button>
            <section
              v-if="preview"
              class="fault-impact-preview"
              aria-label="停用影响确认"
            >
              <h5>停用影响清单</h5>
              <p>
                <strong
                  >{{
                    preview.impact.cancel_reservation_ids.length
                  }}
                  条预约将取消</strong
                >
                ·
                {{ preview.impact.retain_reservation_ids.length }}
                条已登记使用保留
              </p>
              <p v-if="!preview.impact.reservations.length">
                当前没有受影响的有效预约或进行中使用。
              </p>
              <ul class="review-queue">
                <li v-for="item in preview.impact.reservations" :key="item.id">
                  <div>
                    <strong
                      >预约 #{{ item.id }} · {{ item.resource_name }}</strong
                    >
                    <p>
                      {{ item.date }} {{ faultClock(item.start_minute) }}—{{
                        faultClock(item.end_minute)
                      }}（北京时间）
                    </p>
                    <p>{{ item.owner.name }} · {{ item.owner.account }}</p>
                    <p
                      :class="item.effect === 'cancel' ? 'error' : 'confirmed'"
                    >
                      {{
                        item.effect === 'cancel'
                          ? '将取消预约并发送站内通知'
                          : '保留使用记录，需联系负责人处置'
                      }}
                    </p>
                    <small v-if="item.usage_status"
                      >{{ usageStatusLabels[item.usage_status] }} · 使用记录 #{{
                        item.usage_id
                      }}</small
                    >
                  </div>
                </li>
              </ul>
              <label class="fault-confirm"
                ><input
                  v-model="confirmed"
                  type="checkbox"
                />已核对待取消预约及保留的使用记录，确认按此清单停用</label
              >
            </section>
          </template>
          <button
            :class="decision === 'disable' ? 'danger-button' : 'primary'"
            type="submit"
            :disabled="decision === 'disable' && (!preview || !confirmed)"
          >
            {{
              saving
                ? '正在处理…'
                : decision === 'disable'
                  ? '确认停用并处理预约'
                  : '保存核实不成立'
            }}
          </button>
        </fieldset>
      </form>
      <button
        v-if="canManage && fault.status === 'confirmed'"
        :disabled="busy"
        @click="changeStatus('start')"
      >
        开始处理
      </button>
      <FaultRepairPanel
        v-if="
          fault.status === 'confirmed' ||
          fault.status === 'processing' ||
          fault.repair
        "
        :fault="fault"
        :can-manage="canManage && fault.status !== 'archived'"
        :busy="busy"
        @repair="recordRepair"
        @review="reviewRepair"
      />
      <section
        v-if="fault.impacts.length"
        class="fault-impacts"
        aria-label="故障影响处理结果"
      >
        <h5>预约处理结果</h5>
        <article
          v-for="item in fault.impacts"
          :key="item.reservation_id"
          class="review-issue"
        >
          <strong
            >预约 #{{ item.reservation_id }} ·
            {{
              item.effect === 'cancelled'
                ? '已取消并生成系统通知'
                : '已登记使用，保留记录'
            }}</strong
          >
          <p v-if="item.usage_id">使用记录 #{{ item.usage_id }}</p>
          <p v-if="item.handling_note">
            处置情况：{{ item.handling_note }}<br /><small
              >{{ item.handled_by?.name }} ·
              {{ item.handled_at }}（北京时间）</small
            >
          </p>
          <p
            v-else-if="
              item.effect === 'retained' && fault.status !== 'archived'
            "
            class="muted"
          >
            等待管理员记录联系负责人及现场处置情况。
          </p>
          <form
            v-if="
              canManage &&
              fault.status !== 'archived' &&
              item.effect === 'retained'
            "
            class="handover-form"
            @submit.prevent="handle(item.reservation_id)"
          >
            <fieldset :disabled="busy">
              <legend>记录预约 #{{ item.reservation_id }} 的处置</legend>
              <label
                >现场处置情况<textarea
                  v-model="notes[item.reservation_id]"
                  required
                  maxlength="5000"
                  rows="2"
                />
              </label>
              <button type="submit">
                保存处置情况 #{{ item.reservation_id }}
              </button>
            </fieldset>
          </form>
        </article>
      </section>
      <button
        v-if="
          canManage &&
          (fault.status === 'resolved' || fault.status === 'dismissed')
        "
        :disabled="busy"
        @click="changeStatus('archive')"
      >
        归档故障
      </button>
      <p v-if="fault.status === 'archived'" class="muted">
        已归档，仅可查看。若故障再次发生，请重新上报。
      </p>
      <details class="review-history">
        <summary>故障处理历史（{{ fault.history.length }}）</summary>
        <ol>
          <li v-for="event in fault.history" :key="event.id">
            <strong>{{ faultActionLabels[event.action] }}</strong> ·
            {{ event.actor.name }}
            <small>{{ event.recorded_at }}（北京时间）</small>
            <p
              v-if="
                event.action === 'archive' &&
                event.details.previous_fault_status
              "
            >
              归档前状态：{{
                faultStatusLabels[event.details.previous_fault_status]
              }}
            </p>
            <p v-if="event.reservation_id">
              关联预约 #{{ event.reservation_id }}
            </p>
            <p v-if="event.details.description">
              {{ event.details.description }}
            </p>
            <p v-if="event.details.opinion">{{ event.details.opinion }}</p>
            <p v-if="event.details.note">{{ event.details.note }}</p>
            <p v-if="event.details.responsible_person">
              维修责任人：{{ event.details.responsible_person }}
            </p>
            <p v-if="event.details.result">{{ event.details.result }}</p>
            <p v-if="event.details.decision">
              {{
                event.details.decision === 'pass' ? '复查通过' : '复查不通过'
              }}
              <span v-if="event.details.resource_restored"> · 已恢复资源</span>
            </p>
            <p v-if="event.details.attachment_id">
              照片 #{{ event.details.attachment_id }}
            </p>
            <p v-if="event.details.cancel_reservation_ids">
              取消预约：{{
                event.details.cancel_reservation_ids
                  .map((id) => '#' + id)
                  .join('、') || '无'
              }}
            </p>
            <p v-if="event.details.retain_reservation_ids">
              保留使用：{{
                event.details.retain_reservation_ids
                  .map((id) => '#' + id)
                  .join('、') || '无'
              }}
            </p>
          </li>
        </ol>
      </details>
    </template>
  </section>
</template>
