<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type {
  FaultReport,
  RepairInput,
  RepairReviewInput,
} from '../types/faults'
import { faultRepairStatusLabels, faultText } from './resourceFaults'

const props = defineProps<{
  fault: FaultReport
  canManage: boolean
  busy: boolean
}>()
const emit = defineEmits<{
  repair: [input: RepairInput]
  review: [input: RepairReviewInput]
}>()

const responsiblePerson = ref('')
const result = ref('')
const decision = ref<'' | RepairReviewInput['decision']>('')
const opinion = ref('')
const error = ref('')
const repair = computed(() => props.fault.repair)
const canEditRepair = computed(
  () => props.canManage && props.fault.resource.status === 'disabled',
)
const labClosed = computed(
  () =>
    props.fault.resource.type === 'equipment' &&
    props.fault.resource.laboratory_status === 'disabled',
)

watch(
  () => repair.value?.status,
  (status) => {
    responsiblePerson.value =
      status === 'rejected' ? repair.value!.responsible_person : ''
    result.value = ''
  },
  { immediate: true },
)
watch(
  () => props.fault.revision,
  () => {
    decision.value = ''
    opinion.value = ''
    error.value = ''
  },
)

function saveRepair() {
  if (
    props.busy ||
    !canEditRepair.value ||
    (repair.value && repair.value.status !== 'rejected')
  )
    return
  error.value = ''
  try {
    emit('repair', {
      responsible_person: faultText(responsiblePerson.value, '维修责任人', 200),
      result: faultText(result.value, '维修结果'),
    })
  } catch (cause) {
    error.value = (cause as Error).message
  }
}
function saveReview() {
  if (
    props.busy ||
    !canEditRepair.value ||
    repair.value?.status !== 'pending_review' ||
    !decision.value
  )
    return
  error.value = ''
  try {
    emit('review', {
      decision: decision.value,
      opinion: faultText(opinion.value, '复查意见'),
    })
  } catch (cause) {
    error.value = (cause as Error).message
  }
}
</script>

<template>
  <section class="fault-impacts" aria-label="维修与恢复">
    <h5>维修与恢复</h5>
    <article v-if="repair" class="handover-receipt fault-receipt">
      <strong>{{ faultRepairStatusLabels[repair.status] }}</strong>
      <p>维修责任人：{{ repair.responsible_person }}</p>
      <p>维修结果：{{ repair.result }}</p>
      <small
        >{{ repair.recorded_by.name }} ·
        {{ repair.recorded_at }}（北京时间）</small
      >
      <template v-if="repair.reviewed_at">
        <p>复查意见：{{ repair.review_opinion }}</p>
        <small
          >{{ repair.reviewed_by?.name }} ·
          {{ repair.reviewed_at }}（北京时间）</small
        >
      </template>
    </article>
    <p v-else class="muted">尚未登记维修结果。</p>
    <p v-if="repair?.status === 'rejected'">
      本次复查未通过，可在重新检修后登记结果。
    </p>
    <p v-if="repair?.status === 'passed'">
      {{
        fault.resource.status === 'disabled'
          ? '当前资源仍处于停用状态。'
          : fault.resource.type === 'equipment'
            ? '设备自身状态已恢复正常。'
            : '实验室状态已恢复正常，整室预约仍要求室内设备均正常。'
      }}
    </p>
    <p v-if="labClosed" class="usage-blocked">
      所属实验室仍关闭，即使设备维修通过也暂不可预约。
    </p>
    <p
      v-if="fault.impacts.some((item) => item.effect === 'cancelled')"
      class="muted"
    >
      已取消预约仍为取消状态，需要使用时请重新预约。
    </p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <form
      v-if="canEditRepair && (!repair || repair.status === 'rejected')"
      class="handover-form review-main-form"
      @submit.prevent="saveRepair"
    >
      <fieldset :disabled="busy">
        <legend>{{ repair ? '重新登记维修结果' : '登记维修结果' }}</legend>
        <label
          >维修责任人<input
            v-model="responsiblePerson"
            required
            maxlength="200"
        /></label>
        <label
          >维修结果<textarea
            v-model="result"
            required
            maxlength="5000"
            rows="3"
          />
        </label>
        <button type="submit" class="primary">提交维修结果</button>
      </fieldset>
    </form>
    <form
      v-if="canEditRepair && repair?.status === 'pending_review'"
      class="handover-form review-main-form"
      @submit.prevent="saveReview"
    >
      <fieldset :disabled="busy">
        <legend>复查维修结果</legend>
        <label
          >维修复查结论<select v-model="decision" required>
            <option disabled value="">请选择</option>
            <option value="pass">复查通过</option>
            <option value="fail">复查不通过</option>
          </select></label
        >
        <label
          >维修复查意见<textarea
            v-model="opinion"
            required
            maxlength="5000"
            rows="3"
          />
        </label>
        <p v-if="decision === 'pass'" class="muted">
          确认后，若该资源的已确认故障均通过复查，系统将恢复其自身状态。
        </p>
        <p v-if="decision === 'fail'" class="muted">
          资源继续停用，等待重新检修。
        </p>
        <button type="submit" class="primary" :disabled="!decision">
          {{
            decision === 'pass'
              ? '确认复查通过'
              : decision === 'fail'
                ? '退回重新维修'
                : '提交维修复查'
          }}
        </button>
      </fieldset>
    </form>
  </section>
</template>
