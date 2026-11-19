<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { createFault, faultReports } from '../api/faults'
import type { FaultReport, FaultTarget } from '../types/faults'
import { faultInput, faultStatusLabels, faultTargetKey } from './resourceFaults'

const props = defineProps<{ targets: FaultTarget[]; reservationId?: string }>()
const emit = defineEmits<{
  created: [fault: FaultReport]
  busy: [value: boolean]
}>()
const target = ref('')
const description = ref('')
const linkedReservation = ref('')
const busy = ref(false)
const error = ref('')
const uncertain = ref(false)
const recent = ref<FaultReport[] | null>(null)
watch(
  () => props.targets,
  (targets) => {
    if (!targets.some((item) => faultTargetKey(item) === target.value))
      target.value = targets[0] ? faultTargetKey(targets[0]) : ''
  },
  { immediate: true },
)
async function submit() {
  if (busy.value || uncertain.value) return
  error.value = ''
  let input
  try {
    input = faultInput(
      target.value,
      props.targets,
      description.value,
      props.reservationId || linkedReservation.value,
    )
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请检查故障描述。'
    return
  }
  busy.value = true
  emit('busy', true)
  try {
    const fault = await createFault(input)
    description.value = ''
    linkedReservation.value = ''
    emit('created', fault)
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '上报失败，请核对本人上报记录。'
    uncertain.value = true
    recent.value = null
  } finally {
    busy.value = false
    emit('busy', false)
  }
}
async function reconcile() {
  busy.value = true
  emit('busy', true)
  try {
    recent.value = await faultReports()
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '本人上报记录读取失败。'
    recent.value = null
  } finally {
    busy.value = false
    emit('busy', false)
  }
}
onUnmounted(() => emit('busy', false))
function continueEditing() {
  uncertain.value = false
  error.value = ''
}
</script>
<template>
  <form class="handover-form fault-report-form" @submit.prevent="submit">
    <fieldset :disabled="busy || uncertain">
      <legend>上报故障</legend>
      <label
        >故障资源<select v-model="target" required>
          <option value="" disabled>选择资源</option>
          <option
            v-for="item in targets"
            :key="faultTargetKey(item)"
            :value="faultTargetKey(item)"
          >
            {{ item.type === 'laboratory' ? '实验室' : '设备' }} ·
            {{ item.name }} · {{ item.code }}
          </option>
        </select></label
      >
      <p v-if="reservationId" class="muted">
        关联本次预约 #{{ reservationId }}
      </p>
      <label v-else
        >关联预约编号（选填）<input
          v-model="linkedReservation"
          inputmode="numeric"
          pattern="[1-9][0-9]{0,17}"
          placeholder="例如：31"
      /></label>
      <label
        >故障描述<textarea
          v-model="description"
          required
          maxlength="5000"
          rows="3"
          placeholder="说明发现时间、现象及已采取的措施"
        />
      </label>
      <p class="muted">
        上报后可补充 PNG／JPEG 照片。由管理员核实是否需要停用。
      </p>
      <button class="primary" type="submit" :disabled="!targets.length">
        {{ busy ? '正在上报…' : '提交故障上报' }}
      </button>
    </fieldset>
  </form>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <section v-if="uncertain" class="fault-reconcile" aria-label="核对上报结果">
    <p>请先核对已有上报，避免重复提交。填写的描述仍保留。</p>
    <button :disabled="busy" @click="reconcile">读取本人上报记录</button>
    <template v-if="recent">
      <p v-if="!recent.length">尚未读取到本人上报。</p>
      <ul v-else>
        <li v-for="item in recent" :key="item.id">
          <button :disabled="busy" @click="emit('created', item)">
            查看故障 #{{ item.id }}
          </button>
          {{ item.resource.name }} · {{ faultStatusLabels[item.status] }} ·
          {{ item.reported_at }}
          <p>{{ item.description }}</p>
        </li>
      </ul>
      <button :disabled="busy" @click="continueEditing">
        已核对已有上报，继续编辑
      </button>
    </template>
  </section>
</template>
