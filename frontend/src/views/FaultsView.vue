<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { faultReports } from '../api/faults'
import type { AuthenticatedUser } from '../types/auth'
import type { FaultReport, FaultStatus, FaultTarget } from '../types/faults'
import { faultRepairStatusLabels, faultStatusLabels } from './resourceFaults'
import FaultReportForm from './FaultReportForm.vue'
import FaultDetail from './FaultDetail.vue'

const props = defineProps<{
  user: AuthenticatedUser
  labId?: string
  targets?: FaultTarget[]
}>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const records = ref<FaultReport[] | null>(null)
const status = ref<FaultStatus | ''>('')
const loading = ref(false)
const formBusy = ref(false)
const detailBusy = ref(false)
const selected = ref('')
const error = ref('')
const notice = ref('')
const busy = computed(() => loading.value || formBusy.value || detailBusy.value)
watch(busy, (value) => emit('busy', value))
async function refresh() {
  loading.value = true
  error.value = ''
  try {
    records.value = await faultReports(props.labId || '', status.value)
  } catch (cause) {
    records.value = null
    error.value = cause instanceof Error ? cause.message : '故障列表读取失败。'
  } finally {
    loading.value = false
  }
}
function created(fault: FaultReport) {
  selected.value = fault.id
  notice.value = `已读取故障 #${fault.id}，可在详情中补充照片。`
  void refresh()
}
function openFault(id: string) {
  selected.value = id
  notice.value = ''
}
onMounted(refresh)
onUnmounted(() => emit('busy', false))
</script>
<template>
  <section
    :class="labId ? 'faults-page' : 'my-faults'"
    :aria-label="labId ? '故障与停用' : '我的故障上报'"
  >
    <header class="handover-header">
      <div>
        <h2>{{ labId ? '故障与停用' : '我的故障上报' }}</h2>
        <p class="muted">
          {{
            labId
              ? '核实故障、登记维修结果，复查通过后可归档。'
              : '从本人预约详情中上报，查看核实结果和处理记录。'
          }}
        </p>
      </div>
      <button :disabled="busy" @click="refresh">刷新故障列表</button>
    </header>
    <details v-if="labId && targets" class="fault-new-report">
      <summary>上报实验室或设备故障</summary>
      <FaultReportForm
        :targets="targets"
        @created="created"
        @busy="formBusy = $event"
      />
    </details>
    <label class="review-filter"
      >故障状态<select v-model="status" :disabled="busy" @change="refresh">
        <option value="">全部状态</option>
        <option
          v-for="(label, key) in faultStatusLabels"
          :key="key"
          :value="key"
        >
          {{ label }}
        </option>
      </select></label
    >
    <p v-if="loading" role="status">正在读取故障列表…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="records && !records.length" class="muted">
      当前条件下没有故障上报。
    </p>
    <ul v-if="records" class="review-queue" aria-label="故障上报列表">
      <li v-for="item in records" :key="item.id">
        <div>
          <strong>{{ item.resource.name }}</strong>
          <p>
            {{ item.resource.code }} · {{ faultStatusLabels[item.status] }}
            <template v-if="item.repair && item.status !== 'pending_review'">
              · {{ faultRepairStatusLabels[item.repair.status] }}
            </template>
          </p>
          <p class="fault-description">{{ item.description }}</p>
          <small
            >{{ item.reporter.name }} ·
            {{ item.reported_at }}（北京时间）</small
          >
          <p v-if="item.reservation_id">关联预约 #{{ item.reservation_id }}</p>
        </div>
        <button :disabled="busy" @click="openFault(item.id)">
          查看故障 #{{ item.id }}
        </button>
      </li>
    </ul>
    <template v-if="selected">
      <FaultDetail
        :id="selected"
        :key="selected"
        :user="user"
        :lab-id="labId"
        @updated="refresh"
        @busy="detailBusy = $event"
      />
      <button :disabled="busy" @click="selected = ''">收起故障详情</button>
    </template>
  </section>
</template>
