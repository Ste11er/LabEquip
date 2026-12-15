<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { loadArchives, saveArchive } from '../api/archives'
import type { Archives, EquipmentArchive } from '../types/archives'
import type { AuthenticatedUser, ManagedLab } from '../types/auth'
import {
  archiveActionLabels,
  archiveChanges,
  managerNames,
} from './archiveHistory'
import FaultsView from './FaultsView.vue'
import EquipmentWorkbookImport from './EquipmentWorkbookImport.vue'
import ResourceConditionsView from './ResourceConditionsView.vue'
import ResourceHistoryView from './ResourceHistoryView.vue'
import ReservationScheduleView from './ReservationScheduleView.vue'
import UsageChecklistView from './UsageChecklistView.vue'
import UsageAcceptanceView from './UsageAcceptanceView.vue'
import EquipmentChecksView from './EquipmentChecksView.vue'

const props = defineProps<{
  laboratories: ManagedLab[]
  user: AuthenticatedUser
}>()
const emit = defineEmits<{ updated: [] }>()
const labId = ref('')
const data = ref<Archives | null>(null)
const tab = ref<
  | 'laboratory'
  | 'equipment'
  | 'conditions'
  | 'schedule'
  | 'checklist'
  | 'equipment-checks'
  | 'acceptance'
  | 'faults'
  | 'history'
  | 'operating-history'
>('laboratory')
const initialReview = ref('')
function openEquipmentReview(id: string) {
  initialReview.value = id
  tab.value = 'acceptance'
}
const workspaceBusy = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const notice = ref('')
const managers = ref<string[]>([])
const labForm = reactive({
  name: '',
  location: '',
  purpose: '',
  responsible_person: '',
})
const blankEquipment = () => ({
  id: '',
  code: '',
  name: '',
  model: '',
  purchased_on: '',
  accepted_on: '',
  responsible_person: '',
  purpose: '',
  qualification_requirement: '',
})
const equipmentForm = reactive(blankEquipment())
const fields = [
  { key: 'code', label: '设备编号', type: 'text' },
  { key: 'name', label: '设备名称', type: 'text' },
  { key: 'model', label: '型号', type: 'text' },
  { key: 'purchased_on', label: '购入日期', type: 'date' },
  { key: 'accepted_on', label: '验收日期', type: 'date' },
  { key: 'responsible_person', label: '设备负责人', type: 'text' },
  { key: 'purpose', label: '用途', type: 'text' },
] as const
async function refresh() {
  if (!labId.value) {
    data.value = null
    return
  }
  busy.value = true
  errorMessage.value = ''
  data.value = null
  try {
    const result = await loadArchives(labId.value)
    data.value = result
    for (const key of Object.keys(labForm) as (keyof typeof labForm)[])
      labForm[key] = result.laboratory[key]
    managers.value = [...result.managers]
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '读取失败。'
  } finally {
    busy.value = false
  }
}
function switchLab() {
  notice.value = ''
  initialReview.value = ''
  Object.assign(equipmentForm, blankEquipment())
  void refresh()
}
function editEquipment(item?: EquipmentArchive) {
  Object.assign(equipmentForm, blankEquipment())
  if (item)
    for (const key of Object.keys(
      equipmentForm,
    ) as (keyof typeof equipmentForm)[])
      equipmentForm[key] = item[key] ?? ''
  notice.value = ''
}
function importedEquipment(count: number) {
  workspaceBusy.value = false
  notice.value = `已批量入库 ${count} 台设备。`
  void refresh()
}
async function save(action: 'laboratory' | 'equipment' | 'managers') {
  if (busy.value) return
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  let saved = false
  try {
    const payload =
      action === 'laboratory'
        ? labForm
        : action === 'equipment'
          ? equipmentForm
          : { ids: managers.value }
    const result = await saveArchive(labId.value, action, payload)
    notice.value = result.message
    saved = true
    if (action === 'equipment') Object.assign(equipmentForm, blankEquipment())
    emit('updated')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '保存失败。'
  } finally {
    busy.value = false
  }
  if (saved) await refresh()
}
onMounted(() => {
  labId.value = props.laboratories[0]?.id || ''
  void refresh()
})
</script>

<template>
  <section class="archive-page" aria-label="实验室与设备档案">
    <h2>实验室与设备档案</h2>
    <p>维护资源资料、责任人员及设备验收入库记录。</p>
    <label
      >管理实验室
      <select
        v-model="labId"
        :disabled="busy || workspaceBusy"
        @change="switchLab"
      >
        <option value="" disabled>请选择实验室</option>
        <option v-for="lab in laboratories" :key="lab.id" :value="lab.id">
          {{ lab.name }} · {{ lab.code }}
        </option>
      </select>
    </label>
    <p v-if="laboratories.length === 0" role="status">
      尚未分配管理实验室，请联系项目负责人配置。
    </p>
    <button v-if="labId" :disabled="busy || workspaceBusy" @click="refresh">
      刷新档案
    </button>
    <p v-if="busy" role="status">正在处理档案…</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>
    <template v-if="data">
      <nav class="feed-tabs" aria-label="档案栏目">
        <button
          :aria-pressed="tab === 'laboratory'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'laboratory'"
        >
          实验室档案
        </button>
        <button
          :aria-pressed="tab === 'equipment'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'equipment'"
        >
          设备台账
        </button>
        <button
          :aria-pressed="tab === 'conditions'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'conditions'"
        >
          开放与权限
        </button>
        <button
          :aria-pressed="tab === 'schedule'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'schedule'"
        >
          预约安排
        </button>
        <button
          :aria-pressed="tab === 'checklist'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'checklist'"
        >
          结束检查项
        </button>
        <button
          :aria-pressed="tab === 'equipment-checks'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'equipment-checks'"
        >
          设备状态与检查
        </button>
        <button
          :aria-pressed="tab === 'acceptance'"
          :disabled="busy || workspaceBusy"
          @click="openEquipmentReview('')"
        >
          验收与整改
        </button>
        <button
          :aria-pressed="tab === 'history'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'history'"
        >
          变更历史
        </button>
        <button
          :aria-pressed="tab === 'faults'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'faults'"
        >
          故障与停用
        </button>
        <button
          :aria-pressed="tab === 'operating-history'"
          :disabled="busy || workspaceBusy"
          @click="tab = 'operating-history'"
        >
          运行历史
        </button>
      </nav>
      <div v-if="tab === 'laboratory'">
        <form class="archive-form" @submit.prevent="save('laboratory')">
          <fieldset :disabled="busy || workspaceBusy">
            <legend>{{ data.laboratory.code }} · 实验室资料</legend>
            <label>实验室名称<input v-model="labForm.name" required /></label>
            <label>位置<input v-model="labForm.location" required /></label>
            <label>用途<input v-model="labForm.purpose" required /></label>
            <label
              >实验室负责人<input v-model="labForm.responsible_person" required
            /></label>
            <button class="primary" type="submit">保存实验室档案</button>
          </fieldset>
        </form>
        <form
          v-if="data.can_assign_managers"
          class="archive-form"
          @submit.prevent="save('managers')"
        >
          <fieldset :disabled="busy || workspaceBusy">
            <legend>实验室管理授权</legend>
            <label
              v-for="person in data.administrator_options"
              :key="person.id"
              class="manager-choice"
              ><input v-model="managers" type="checkbox" :value="person.id" />{{
                person.name
              }}（{{ person.account }}）</label
            >
            <p v-if="!data.administrator_options.length">
              暂无可分配的实验室管理员。
            </p>
            <button type="submit">保存管理员关系</button>
          </fieldset>
        </form>
      </div>
      <div v-else-if="tab === 'equipment'">
        <header class="archive-list-header">
          <h3>设备台账</h3>
          <button :disabled="busy || workspaceBusy" @click="editEquipment()">
            新增设备
          </button>
        </header>
        <EquipmentWorkbookImport
          :key="labId"
          :lab-id="labId"
          :lab-name="data.laboratory.name"
          :lab-code="data.laboratory.code"
          :disabled="busy"
          @busy="workspaceBusy = $event"
          @saved="importedEquipment"
        />
        <p v-if="!data.equipment.length" role="status">尚未登记设备。</p>
        <article
          v-for="item in data.equipment"
          :key="item.id"
          class="archive-equipment"
        >
          <h4>
            {{ item.name }} <small>{{ item.code }}</small>
          </h4>
          <p>
            {{ item.model || '型号未填写' }} · 负责人：{{
              item.responsible_person || '未填写'
            }}
          </p>
          <p>
            归属：{{ data.laboratory.name }} · 购入
            {{ item.purchased_on || '未填写' }} · 验收
            {{ item.accepted_on || '未填写' }}
          </p>
          <p>
            用途：{{ item.purpose || '未填写' }}；资格要求：{{
              item.qualification_requirement || '无额外要求'
            }}
          </p>
          <button
            :disabled="busy || workspaceBusy"
            :aria-label="`编辑设备 ${item.code}`"
            @click="editEquipment(item)"
          >
            编辑档案
          </button>
        </article>
        <form class="archive-form" @submit.prevent="save('equipment')">
          <fieldset :disabled="busy || workspaceBusy">
            <legend>
              {{ equipmentForm.id ? '编辑设备档案' : '设备验收入库' }}
            </legend>
            <p>归属实验室：{{ data.laboratory.name }}</p>
            <label v-for="field in fields" :key="field.key"
              >{{ field.label
              }}<input
                v-model="equipmentForm[field.key]"
                :type="field.type"
                required
            /></label>
            <label
              >设备资格要求（普通设备可留空）<textarea
                v-model="equipmentForm.qualification_requirement"
                rows="2"
              />
            </label>
            <button class="primary" type="submit">
              {{ equipmentForm.id ? '保存设备档案' : '登记入库' }}
            </button>
            <button
              v-if="equipmentForm.id"
              type="button"
              @click="editEquipment()"
            >
              取消编辑
            </button>
          </fieldset>
        </form>
      </div>
      <ResourceConditionsView
        v-else-if="tab === 'conditions'"
        :key="labId"
        :lab-id="labId"
        @busy="workspaceBusy = $event"
      />
      <ReservationScheduleView
        v-else-if="tab === 'schedule'"
        :key="labId"
        :lab-id="labId"
        :equipment="data.equipment"
        @busy="workspaceBusy = $event"
      />
      <UsageChecklistView
        v-else-if="tab === 'checklist'"
        :key="labId"
        :lab-id="labId"
        @busy="workspaceBusy = $event"
      />
      <UsageAcceptanceView
        v-else-if="tab === 'acceptance'"
        :key="labId"
        :lab-id="labId"
        :initial-reservation-id="initialReview"
        @busy="workspaceBusy = $event"
      />
      <EquipmentChecksView
        v-else-if="tab === 'equipment-checks'"
        :key="labId"
        :lab-id="labId"
        :equipment-options="data.equipment"
        @review="openEquipmentReview"
      />
      <FaultsView
        v-else-if="tab === 'faults'"
        :key="labId"
        :lab-id="labId"
        :user="user"
        :targets="[
          {
            type: 'laboratory',
            id: labId,
            name: data.laboratory.name,
            code: data.laboratory.code,
          },
          ...data.equipment.map((item) => ({
            type: 'equipment' as const,
            id: item.id,
            name: item.name,
            code: item.code,
          })),
        ]"
        @busy="workspaceBusy = $event"
      />
      <ResourceHistoryView
        v-else-if="tab === 'operating-history'"
        :key="labId"
        :lab-id="labId"
        :equipment="data.equipment"
        :administrators="data.administrator_options"
      />
      <div v-else>
        <h3>变更历史</h3>
        <p>以下时间均为北京时间。</p>
        <p v-if="!data.history.length" role="status">暂无档案变更。</p>
        <details
          v-for="item in data.history"
          :key="item.id"
          class="archive-history"
        >
          <summary>
            {{ item.recorded_at }} · {{ item.actor_name }} ·
            {{ archiveActionLabels[item.action] }}
          </summary>
          <p v-if="item.action === 'managers'">
            {{ managerNames(item.before_data, data.administrator_options) }} →
            {{ managerNames(item.after_data, data.administrator_options) }}
          </p>
          <dl v-else>
            <div
              v-for="change in archiveChanges(
                item.before_data,
                item.after_data,
              )"
              :key="change.label"
            >
              <dt>{{ change.label }}</dt>
              <dd>{{ change.value }}</dd>
            </div>
          </dl>
        </details>
      </div>
    </template>
  </section>
</template>
