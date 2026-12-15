<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { cancelManagedReservation, managedReservations } from '../api/resources'
import type {
  ManagedReservation,
  ManagedReservationFilters,
} from '../types/resources'
const props = defineProps<{
  labId: string
  equipment: { id: string; code: string; name: string }[]
}>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const emptyFilters: ManagedReservationFilters = {
  from: '',
  to: '',
  equipmentId: '',
  status: '',
}
const filters = reactive({ ...emptyFilters })
const records = ref<ManagedReservation[] | null>(null)
const selected = ref<ManagedReservation | null>(null)
const loading = ref(false)
const errorMessage = ref('')
const confirming = ref(false)
const cancelling = ref(false)
const reason = ref('')
const cancellationMessage = ref('')
const cancellationError = ref('')
const sources = {
  user: '本人取消',
  administrator: '管理员取消',
  system: '系统取消',
}
watch([loading, cancelling], ([reading, writing]) =>
  emit('busy', reading || writing),
)
watch(selected, () => {
  confirming.value = false
  reason.value = ''
})
async function load() {
  if (loading.value) return
  if (filters.from && filters.to && filters.from > filters.to) {
    errorMessage.value = '起始日期须早于或等于截止日期。'
    selected.value = null
    return
  }
  loading.value = true
  errorMessage.value = ''
  records.value = null
  selected.value = null
  try {
    records.value = (
      await managedReservations(props.labId, { ...filters })
    ).reservations
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '查询预约安排失败。'
  } finally {
    loading.value = false
  }
}
function reset() {
  Object.assign(filters, emptyFilters)
  void load()
}
async function revoke() {
  if (!selected.value?.can_cancel || !reason.value.trim() || cancelling.value)
    return
  const id = selected.value.id
  cancelling.value = true
  cancellationMessage.value = ''
  cancellationError.value = ''
  try {
    const result = await cancelManagedReservation(
      props.labId,
      id,
      reason.value.trim(),
    )
    cancellationMessage.value = `预约 #${id} ${result.message}`
  } catch (error) {
    cancellationError.value =
      error instanceof Error ? error.message : '撤销失败，请刷新预约安排。'
  } finally {
    await load()
    cancelling.value = false
  }
}
onMounted(load)
</script>
<template>
  <section
    class="my-reservations reservation-schedule"
    aria-label="实验室预约安排"
  >
    <header>
      <h3>预约安排</h3>
      <button :disabled="loading || cancelling" @click="load">刷新安排</button>
    </header>
    <form class="schedule-filters" @submit.prevent="load">
      <fieldset :disabled="loading || cancelling">
        <label>起始日期<input v-model="filters.from" type="date" /></label>
        <label>截止日期<input v-model="filters.to" type="date" /></label>
        <label
          >设备（含相关整室预约）<select v-model="filters.equipmentId">
            <option value="">全部资源</option>
            <option v-for="item in equipment" :key="item.id" :value="item.id">
              {{ item.name }} · {{ item.code }}
            </option>
          </select></label
        >
        <label
          >预约状态<select v-model="filters.status">
            <option value="">全部状态</option>
            <option value="confirmed">已确认</option>
            <option value="cancelled">已取消</option>
          </select></label
        >
        <button class="primary" type="submit">查询安排</button
        ><button type="button" @click="reset">重置安排筛选</button>
      </fieldset>
    </form>
    <p>
      按北京时间的预约日期筛选，包含起止日期。按设备筛选时也显示相关整室预约。
    </p>
    <p v-if="cancellationMessage" role="status" class="success">
      {{ cancellationMessage }}
    </p>
    <p v-if="cancellationError" role="alert" class="error">
      {{ cancellationError }}
    </p>
    <p v-if="loading" role="status">正在读取预约安排…</p>
    <p v-else-if="errorMessage" class="error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else-if="records">
      <p v-if="!records.length" role="status">未找到符合条件的预约安排。</p>
      <div v-else class="table-scroll">
        <table>
          <caption>
            所属实验室预约安排 · 共
            {{
              records.length
            }}
            条
          </caption>
          <thead>
            <tr>
              <th scope="col">预约资源</th>
              <th scope="col">负责人</th>
              <th scope="col">时间</th>
              <th scope="col">状态与处理结果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in records" :key="item.id">
              <th scope="row">
                <button
                  :aria-label="`查看安排 #${item.id}`"
                  :disabled="cancelling"
                  @click="selected = item"
                >
                  查看预约 #{{ item.id }}</button
                ><strong>{{ item.resource.name }}</strong
                ><small
                  >{{
                    item.resource.type === 'laboratory'
                      ? '整室预约'
                      : '设备预约'
                  }}
                  · {{ item.resource.code }}</small
                >
              </th>
              <td data-label="负责人">
                <div class="cell-content">
                  {{ item.owner.name || '未填写'
                  }}<small
                    >{{ item.owner.role === 'student' ? '学生' : '教师' }} ·
                    {{ item.owner.account || '未记录账号' }}</small
                  >
                </div>
              </td>
              <td data-label="预约时间">
                <div class="cell-content">
                  {{ item.date
                  }}<small>{{ item.start_time }}—{{ item.end_time }}</small>
                </div>
              </td>
              <td data-label="处理结果">
                <div class="cell-content">
                  <span :class="item.status">{{
                    item.status === 'confirmed' ? '已确认' : '已取消'
                  }}</span
                  ><template v-if="item.cancellation"
                    ><small>{{
                      item.cancellation.source
                        ? sources[item.cancellation.source]
                        : '来源未记录'
                    }}</small>
                    <p>{{ item.cancellation.reason || '原因未记录' }}</p>
                    <small>{{
                      item.cancellation.cancelled_at || '取消时间未记录'
                    }}</small></template
                  >
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <section
      v-if="selected"
      class="reservation-detail"
      aria-label="管理预约详情"
    >
      <h3>预约 #{{ selected.id }} · {{ selected.resource.name }}</h3>
      <p>
        {{ selected.resource.type === 'laboratory' ? '整室预约' : '设备预约' }}
        · {{ selected.resource.code }}
      </p>
      <p>
        负责人：{{ selected.owner.name || '未填写' }}（{{
          selected.owner.role === 'student' ? '学生' : '教师'
        }}
        · {{ selected.owner.account || '未记录账号' }}）
      </p>
      <p>
        {{ selected.date }} {{ selected.start_time }}—{{
          selected.end_time
        }}（北京时间）
      </p>
      <template v-if="selected.resource.type === 'laboratory'"
        ><p>用途：{{ selected.purpose || '未记录' }}</p>
        <p>
          其他参与者：{{
            selected.participants?.length
              ? selected.participants
                  .map(
                    (person) =>
                      `${person.name || '未记录姓名'}（${person.role === 'student' ? '学生' : '教师'} · ${person.account || '未记录账号'}）`,
                  )
                  .join('、')
              : '无'
          }}
        </p></template
      >
      <p>状态：{{ selected.status === 'confirmed' ? '已确认' : '已取消' }}</p>
      <template v-if="selected.cancellation"
        ><p>
          取消来源：{{
            selected.cancellation.source
              ? sources[selected.cancellation.source]
              : '未记录'
          }}
        </p>
        <p>取消原因：{{ selected.cancellation.reason || '未记录' }}</p>
        <p>
          取消时间：{{
            selected.cancellation.cancelled_at || '未记录'
          }}（北京时间）
        </p>
        <p v-if="selected.cancellation.actor">
          操作人：{{ selected.cancellation.actor.name }}
        </p>
      </template>
      <form v-if="confirming" class="archive-form" @submit.prevent="revoke">
        <fieldset :disabled="cancelling">
          <legend>撤销预约 #{{ selected.id }}</legend>
          <p>撤销后释放本条预约的时段，并通知预约人。</p>
          <label
            >撤销原因<textarea
              v-model="reason"
              required
              maxlength="5000"
              rows="2"
            />
          </label>
          <button
            class="danger-button"
            type="submit"
            :disabled="!reason.trim()"
          >
            确认撤销
          </button>
          <button type="button" @click="confirming = false">
            返回预约详情
          </button>
        </fieldset>
      </form>
      <button
        v-else-if="selected.can_cancel"
        type="button"
        class="danger-button"
        @click="confirming = true"
      >
        撤销预约
      </button>
      <p v-else-if="selected.status === 'confirmed'">
        {{ selected.cancellation_block_reason }}
      </p>
      <button :disabled="cancelling" @click="selected = null">
        收起安排详情
      </button>
    </section>
  </section>
</template>
