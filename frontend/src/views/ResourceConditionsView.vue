<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import {
  loadConditions,
  previewOpenings,
  saveConditions,
} from '../api/archives'
import type {
  OpeningConfirmation,
  OpeningPeriod,
  ResourceConditions,
  ResourcePermission,
} from '../types/conditions'
const props = defineProps<{ labId: string }>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const data = ref<ResourceConditions | null>(null)
const busy = ref(false)
const errorMessage = ref('')
const notice = ref('')
const view = ref<'opening' | 'permission' | 'category'>('opening')
const resourceId = ref('')
const date = ref(
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai' }).format(
    new Date(),
  ),
)
const windows = ref<{ start: string; end: string }[]>([])
const openingDialog = ref<HTMLDialogElement | null>(null)
const pendingOpening = ref<{
  date: string
  windows: OpeningPeriod[]
  confirmation: OpeningConfirmation
} | null>(null)
const personKey = ref('')
const permissionType = ref<'admission' | 'equipment' | 'category'>('admission')
const targetId = ref('')
const accessRequirement = ref('')
const categoryEquipment = ref('')
const categoryId = ref('')
const categoryCode = ref('')
const categoryName = ref('')
const peopleFilter = ref('')
const newStudent = ref({ campus_id: '', name: '' })
const people = computed(
  () =>
    data.value?.people.filter((person) =>
      `${person.name} ${person.account}`.includes(peopleFilter.value.trim()),
    ) || [],
)
const usedCategories = computed(
  () =>
    data.value?.categories.filter((c) =>
      data.value?.category_scopes.some((scope) => scope.category_id === c.id),
    ) || [],
)
const selectedCategoryScope = computed(() =>
  (data.value?.category_scopes || [])
    .filter((scope) => scope.category_id === targetId.value)
    .map((scope) => {
      const [role, id] = personKey.value.split(':')
      const granted = data.value?.permissions.some(
        (p) =>
          p.role === role &&
          p.person_id === id &&
          p.category_id === targetId.value &&
          p.laboratory_id === scope.laboratory_id,
      )
      return { ...scope, granted }
    }),
)
const localPermissions = computed(
  () =>
    data.value?.permissions.filter(
      (permission) => permission.laboratory_id === props.labId,
    ) || [],
)
const currentPermission = computed(() => {
  const [role, id] = personKey.value.split(':')
  return (
    data.value?.permissions.some(
      (p) =>
        p.role === role &&
        p.person_id === id &&
        (permissionType.value === 'admission'
          ? p.type === 'admission'
          : p.type === 'qualification' &&
            (permissionType.value === 'equipment'
              ? p.equipment_id === targetId.value
              : p.category_id === targetId.value)),
    ) || false
  )
})
watch(busy, (value) => emit('busy', value))
function clock(minute: number) {
  return `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`
}
function minute(clock: string) {
  const [h, m] = clock.split(':').map(Number)
  return h * 60 + m
}
function periodText(periods: OpeningPeriod[]) {
  return periods
    .map((p) => `${clock(p.start_minute)}—${clock(p.end_minute)}`)
    .join('、')
}
function syncWindows() {
  windows.value = (data.value?.openings || [])
    .filter(
      (o) =>
        o.opening_date === date.value &&
        o.resource_type === (resourceId.value ? 'equipment' : 'laboratory') &&
        o.resource_id === (resourceId.value || props.labId),
    )
    .map((o) => ({ start: clock(o.start_minute), end: clock(o.end_minute) }))
}
async function refresh() {
  busy.value = true
  errorMessage.value = ''
  data.value = null
  try {
    data.value = await loadConditions(props.labId)
    accessRequirement.value = data.value.access_requirement
    syncWindows()
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '读取使用条件失败。'
  } finally {
    busy.value = false
  }
}
async function save(
  action: 'opening' | 'permission' | 'category' | 'requirement' | 'student',
  payload: object,
) {
  if (busy.value) return
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  let saved = false
  try {
    const result = await saveConditions(props.labId, action, payload)
    notice.value =
      result.message +
      (result.cancelled_reservation_ids.length
        ? ` 已取消 ${result.cancelled_reservation_ids.length} 条不再满足条件的预约，并生成站内通知。`
        : '')
    saved = true
    if (action === 'student') newStudent.value = { campus_id: '', name: '' }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '保存失败。'
  } finally {
    busy.value = false
  }
  if (saved) await refresh()
}
async function saveOpenings() {
  if (busy.value) return
  if (
    windows.value.some(
      (w) =>
        !w.start ||
        !w.end ||
        minute(w.start) % 30 ||
        minute(w.end) % 30 ||
        minute(w.start) >= minute(w.end),
    )
  ) {
    errorMessage.value = '请填写有效的半小时时段，结束晚于开始。'
    return
  }
  const payload = {
    equipment_id: resourceId.value,
    date: date.value,
    windows: windows.value.map((w) => ({
      start_minute: minute(w.start),
      end_minute: minute(w.end),
    })),
  }
  if (resourceId.value) {
    await save('opening', payload)
    return
  }
  errorMessage.value = ''
  notice.value = ''
  busy.value = true
  try {
    const { confirmation } = await previewOpenings(props.labId, payload)
    if (confirmation) {
      pendingOpening.value = { ...payload, confirmation }
      await nextTick()
      openingDialog.value?.showModal()
      return
    }
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '读取开放安排影响失败。'
    return
  } finally {
    busy.value = false
  }
  await save('opening', payload)
}
function confirmOpening() {
  if (!pendingOpening.value) return
  const payload = pendingOpening.value
  openingDialog.value?.close()
  void save('opening', payload)
}
function authorize(grant: boolean) {
  const [role, id] = personKey.value.split(':')
  if (!id || (permissionType.value !== 'admission' && !targetId.value)) {
    errorMessage.value = '请选择人员和授权范围。'
    return
  }
  void save('permission', {
    person: { role, id },
    type: permissionType.value === 'admission' ? 'admission' : 'qualification',
    grant,
    equipment_id: permissionType.value === 'equipment' ? targetId.value : '',
    category_id: permissionType.value === 'category' ? targetId.value : '',
  })
}
function saveCategory() {
  void save('category', {
    equipment_id: categoryEquipment.value,
    category_id: categoryId.value,
    code: categoryCode.value,
    name: categoryName.value,
  })
}
function personName(p: ResourcePermission) {
  const person = data.value?.people.find(
    (x) => x.role === p.role && x.id === p.person_id,
  )
  return person ? `${person.name}（${person.account}）` : '人员已失效'
}
function permissionName(p: ResourcePermission) {
  return p.type === 'admission'
    ? '实验室准入'
    : p.equipment_id
      ? `设备：${data.value?.equipment.find((e) => e.id === p.equipment_id)?.name || p.equipment_id}`
      : `类别：${data.value?.categories.find((c) => c.id === p.category_id)?.name || p.category_id}`
}
onMounted(refresh)
</script>
<template>
  <section aria-label="开放安排与使用权限">
    <dialog
      ref="openingDialog"
      class="cancel-dialog"
      aria-labelledby="opening-confirmation-title"
      @close="pendingOpening = null"
    >
      <template v-if="pendingOpening">
        <h3 id="opening-confirmation-title">确认移除实验室开放时段</h3>
        <p>
          {{ pendingOpening.date }}（北京时间） ·
          {{ periodText(pendingOpening.confirmation.removed) }}
        </p>
        <ul v-if="pendingOpening.confirmation.impacts.length">
          <li
            v-for="device in pendingOpening.confirmation.impacts"
            :key="device.id"
          >
            <strong>{{ device.name }} · {{ device.code }}</strong>
            <div>移除 {{ periodText(device.removed) }}</div>
            <div>
              当日保留 {{ periodText(device.remaining) || '无开放时段' }}
            </div>
          </li>
        </ul>
        <p v-else>当天没有设备开放时段受影响。</p>
        <form method="dialog">
          <button type="submit" autofocus>返回编辑</button>
          <button type="button" class="primary" @click="confirmOpening">
            确认联动移除
          </button>
        </form>
      </template>
    </dialog>
    <button :disabled="busy" @click="refresh">刷新使用条件</button>
    <p v-if="busy" role="status">正在处理使用条件…</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>
    <template v-if="data">
      <nav class="feed-tabs" aria-label="使用条件栏目">
        <button
          :disabled="busy"
          :aria-pressed="view === 'opening'"
          @click="view = 'opening'"
        >
          开放时间
        </button>
        <button
          :disabled="busy"
          :aria-pressed="view === 'permission'"
          @click="view = 'permission'"
        >
          人员权限
        </button>
        <button
          :disabled="busy"
          :aria-pressed="view === 'category'"
          @click="view = 'category'"
        >
          设备类别
        </button>
      </nav>
      <form
        v-if="view === 'opening'"
        class="archive-form"
        @submit.prevent="saveOpenings"
      >
        <fieldset :disabled="busy">
          <legend>按日开放安排</legend>
          <label
            >开放资源<select v-model="resourceId" @change="syncWindows">
              <option value="">整间实验室</option>
              <option v-for="e in data.equipment" :key="e.id" :value="e.id">
                {{ e.name }} · {{ e.code }}
              </option>
            </select></label
          >
          <label
            >日期（北京时间）<input
              v-model="date"
              type="date"
              required
              @change="syncWindows"
          /></label>
          <p>
            以 30
            分钟为单位。设备开放须在实验室开放范围内；保存不能影响有效预约。
          </p>
          <div
            v-for="(window, index) in windows"
            :key="index"
            class="opening-window"
          >
            <label
              >开始时间<input
                v-model="window.start"
                type="time"
                step="1800"
                required
                :aria-label="`第 ${index + 1} 段开始时间`"
            /></label>
            <label
              >结束时间<select
                v-model="window.end"
                :aria-label="`第 ${index + 1} 段结束时间`"
                required
              >
                <option value="" disabled>选择结束时间</option>
                <option v-for="n in 48" :key="n" :value="clock(n * 30)">
                  {{ clock(n * 30) }}
                </option>
              </select></label
            >
            <button
              type="button"
              :aria-label="`移除第 ${index + 1} 个开放区间`"
              @click="windows.splice(index, 1)"
            >
              移除
            </button>
          </div>
          <p v-if="!windows.length">
            当天未安排开放区间。保存空列表表示当天不开放。
          </p>
          <button
            type="button"
            @click="windows.push({ start: '09:00', end: '17:00' })"
          >
            添加开放区间
          </button>
          <button class="primary" type="submit">保存开放安排</button>
        </fieldset>
      </form>
      <div v-else-if="view === 'permission'">
        <form
          class="archive-form"
          @submit.prevent="save('student', newStudent)"
        >
          <fieldset :disabled="busy">
            <legend>添加学生到本实验室</legend>
            <label
              >校园学号<input
                v-model.trim="newStudent.campus_id"
                required
                maxlength="128"
            /></label>
            <label
              >姓名<input
                v-model.trim="newStudent.name"
                required
                maxlength="128"
            /></label>
            <p>已有学号会沿用该学生的记录，并为其授予本实验室准入。</p>
            <button type="submit">添加学生</button>
          </fieldset>
        </form>
        <form
          class="archive-form"
          @submit.prevent="
            save('requirement', { access_requirement: accessRequirement })
          "
        >
          <fieldset :disabled="busy">
            <legend>实验室准入说明</legend>
            <label
              >准入要求<textarea v-model="accessRequirement" rows="2" /></label
            ><button type="submit">保存准入说明</button>
          </fieldset>
        </form>
        <form class="archive-form" @submit.prevent="authorize(true)">
          <fieldset :disabled="busy">
            <legend>人员授权</legend>
            <p>
              培训和审核在线下完成，此处登记结果。实验室准入与设备操作资格分别管理。
            </p>
            <label
              >查找人员<input
                v-model="peopleFilter"
                placeholder="姓名或学号／账号"
            /></label>
            <label
              >授权人员<select v-model="personKey" required>
                <option value="" disabled>选择人员</option>
                <option
                  v-for="person in people"
                  :key="`${person.role}:${person.id}`"
                  :value="`${person.role}:${person.id}`"
                >
                  {{ person.name }} ·
                  {{ person.role === 'student' ? '学生' : '教师' }} ·
                  {{ person.account }}
                </option>
              </select></label
            >
            <p v-if="!people.length">
              暂无匹配人员，学生首次校园登录后才会出现在名单中。
            </p>
            <label
              >授权类型<select v-model="permissionType" @change="targetId = ''">
                <option value="admission">实验室准入</option>
                <option value="equipment">单台设备资格</option>
                <option value="category">设备类别资格</option>
              </select></label
            >
            <label v-if="permissionType === 'equipment'"
              >授权设备<select v-model="targetId" required>
                <option value="" disabled>选择设备</option>
                <option v-for="e in data.equipment" :key="e.id" :value="e.id">
                  {{ e.name }} · {{ e.code }}
                </option>
              </select></label
            >
            <label v-if="permissionType === 'category'"
              >授权类别<select v-model="targetId" required>
                <option value="" disabled>选择类别</option>
                <option v-for="c in usedCategories" :key="c.id" :value="c.id">
                  {{ c.name }} · {{ c.code }}
                </option>
              </select></label
            >
            <p v-if="permissionType !== 'category'">
              当前状态：{{
                currentPermission ? '已授权' : '未授权'
              }}。撤销后将重新核对受影响的未开始预约，不再满足条件的预约会被取消并通知。
            </p>
            <template v-else-if="selectedCategoryScope.length">
              <p>
                一次授权覆盖以下受管实验室的同类设备。预约和使用仍需相应实验室准入。
              </p>
              <ul>
                <li
                  v-for="scope in selectedCategoryScope"
                  :key="scope.laboratory_id"
                >
                  {{ scope.name }}（{{ scope.code }}） ·
                  {{ scope.device_count }} 台
                  <span v-if="personKey">
                    · {{ scope.granted ? '已授权' : '未授权' }}</span
                  >
                </li>
              </ul>
              <p>撤销会重新核对这些实验室的预约，仍有单台资格的预约可保留。</p>
            </template>
            <button
              class="primary"
              type="submit"
              :disabled="
                permissionType === 'category' &&
                !selectedCategoryScope.some((scope) => scope.device_count > 0)
              "
            >
              授予权限</button
            ><button
              type="button"
              :disabled="!currentPermission"
              @click="authorize(false)"
            >
              撤销权限
            </button>
          </fieldset>
        </form>
        <h3>本实验室授权记录</h3>
        <p v-if="!localPermissions.length">暂无授权记录。</p>
        <article
          v-for="(p, index) in localPermissions"
          :key="index"
          class="archive-equipment"
        >
          <strong>{{ personName(p) }}</strong>
          <p>{{ permissionName(p) }}</p>
        </article>
      </div>
      <form v-else class="archive-form" @submit.prevent="saveCategory">
        <fieldset :disabled="busy">
          <legend>设备类别归属</legend>
          <label
            >分类设备<select v-model="categoryEquipment" required>
              <option value="" disabled>选择设备</option>
              <option v-for="e in data.equipment" :key="e.id" :value="e.id">
                {{ e.name }} · 当前类别：{{
                  data.categories.find((c) => c.id === e.category_id)?.name ||
                  '未分类'
                }}
              </option>
            </select></label
          >
          <label
            >设备类别<select v-model="categoryId">
              <option value="">新建类别</option>
              <option v-for="c in data.categories" :key="c.id" :value="c.id">
                {{ c.name }} · {{ c.code }}
              </option>
            </select></label
          >
          <template v-if="!categoryId"
            ><label>新类别编号<input v-model="categoryCode" required /></label
            ><label>新类别名称<input v-model="categoryName" required /></label
          ></template>
          <p>存在有效预约时不能变更设备类别。</p>
          <button class="primary" type="submit">保存设备类别</button>
        </fieldset>
      </form>
    </template>
  </section>
</template>
