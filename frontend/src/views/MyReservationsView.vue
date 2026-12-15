<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import UsageRegistration from './UsageRegistration.vue'
import ResourceDetailView from './ResourceDetailView.vue'
import IncomingHandover from './IncomingHandover.vue'
import {
  cancelReservation,
  myReservation,
  myReservations,
} from '../api/resources'
import type { MyReservation, MyReservationsResult } from '../types/resources'
import type { AuthenticatedUser } from '../types/auth'

defineProps<{ user: AuthenticatedUser }>()

const result = ref<MyReservationsResult | null>(null)
const loading = ref(true)
const detailLoading = ref(false)
const errorMessage = ref('')
const detailError = ref('')
const selected = ref<MyReservation | null>(null)
const reservationDetail = ref<HTMLElement | null>(null)
const rescheduling = ref(false)
const rescheduleNotice = ref('')
const cancelDialog = ref<HTMLDialogElement | null>(null)
const pendingCancel = ref<MyReservation | null>(null)
const cancelReason = ref('')
const cancelError = ref('')
const cancelling = ref(false)
const cancellationNotice = ref('')
const registering = ref(false)
const sources = {
  user: '本人取消',
  administrator: '管理员取消',
  system: '系统取消',
}

async function refresh() {
  loading.value = true
  errorMessage.value = ''
  detailError.value = ''
  selected.value = null
  result.value = null
  try {
    result.value = await myReservations()
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '本人预约查询失败。'
  } finally {
    loading.value = false
  }
}

async function openReservation(id: string) {
  detailLoading.value = true
  detailError.value = ''
  selected.value = null
  try {
    selected.value = await myReservation(id)
    await nextTick()
    reservationDetail.value?.focus()
  } catch (error) {
    detailError.value =
      error instanceof Error ? error.message : '预约详情查询失败。'
  } finally {
    detailLoading.value = false
  }
}

async function refreshAfterUsage() {
  const id = selected.value?.id
  if (!id) return
  try {
    const [list, detail] = await Promise.all([
      myReservations(),
      myReservation(id),
    ])
    result.value = list
    if (selected.value?.id === id) selected.value = detail
  } catch (error) {
    detailError.value =
      error instanceof Error ? error.message : '预约状态刷新失败，请稍后重试。'
  }
}

function beginReschedule() {
  rescheduleNotice.value = ''
  rescheduling.value = true
}

async function finishReschedule(message: string) {
  rescheduling.value = false
  rescheduleNotice.value = message
  await refreshAfterUsage()
}

function beginCancel(item: MyReservation) {
  pendingCancel.value = item
  cancelReason.value = ''
  cancelError.value = ''
  cancellationNotice.value = ''
  cancelDialog.value?.showModal()
}

function onCancelDialog(event: Event) {
  if (cancelling.value) event.preventDefault()
}

async function submitCancellation() {
  if (!pendingCancel.value || cancelling.value) return
  cancelling.value = true
  cancelError.value = ''
  const id = pendingCancel.value.id
  try {
    const receipt = await cancelReservation(id, cancelReason.value)
    cancellationNotice.value = `预约 #${receipt.reservation.id}：${receipt.message}`
    cancelDialog.value?.close()
  } catch (error) {
    cancelError.value =
      error instanceof Error
        ? error.message
        : '取消失败，请刷新本人预约确认状态。'
  } finally {
    await refresh()
    cancelling.value = false
  }
}

let timer: ReturnType<typeof setInterval>
onMounted(() => {
  void refresh()
  timer = setInterval(async () => {
    const current = result.value
    if (!current || loading.value) return
    try {
      const latest = await myReservations()
      if (current === result.value)
        current.overtime_notifications = latest.overtime_notifications
    } catch {
      // The next poll or a manual refresh will retry.
    }
  }, 10_000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <ResourceDetailView
    v-if="selected && rescheduling"
    :resource="selected.resource"
    :rescheduling="selected"
    :can-book-equipment="true"
    @close="rescheduling = false"
    @rescheduled="finishReschedule"
  />
  <section
    v-else
    class="my-reservations"
    aria-labelledby="my-reservations-heading"
  >
    <header>
      <h2 id="my-reservations-heading">我的预约与处理结果</h2>
      <button
        :disabled="loading || detailLoading || cancelling || registering"
        @click="refresh"
      >
        刷新记录
      </button>
    </header>
    <p v-if="cancellationNotice" class="success" role="status">
      {{ cancellationNotice }}
    </p>
    <p v-if="loading" role="status">正在读取本人预约…</p>
    <p v-else-if="errorMessage" class="error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else-if="result">
      <section
        v-if="result.overtime_notifications?.length"
        class="notifications"
        aria-label="使用超时通知"
      >
        <h3><AppIcon name="bell" />使用超时通知</h3>
        <ul>
          <li
            v-for="notice in result.overtime_notifications"
            :key="notice.reservation_id"
          >
            <p>
              {{ notice.resource_name }} 的预约已于
              {{ notice.scheduled_end }} 届满（北京时间）。
            </p>
            <p>
              {{
                notice.usage_ended
                  ? '已登记实际结束时间。'
                  : '使用尚未结束，请处理结束检查与交接。'
              }}
            </p>
            <button
              :disabled="detailLoading || registering"
              @click="openReservation(notice.reservation_id)"
            >
              查看结束检查 #{{ notice.reservation_id }}
            </button>
          </li>
        </ul>
      </section>
      <section
        v-if="result.notifications.length"
        class="notifications"
        aria-label="预约取消通知"
      >
        <h3><AppIcon name="bell" />预约取消通知</h3>
        <ul>
          <li
            v-for="notice in result.notifications"
            :key="notice.reservation_id"
          >
            <p>
              预约 #{{ notice.reservation_id }} 已被{{
                notice.source === 'administrator' ? '管理员' : '系统'
              }}取消：{{ notice.resource_name }}，{{ notice.date }}
              {{ notice.start_time }}—{{ notice.end_time }}。
            </p>
            <p>原因：{{ notice.reason || '取消原因未记录' }}</p>
            <p>取消时间：{{ notice.cancelled_at || '未记录' }}（北京时间）</p>
            <button
              :disabled="detailLoading || registering"
              @click="openReservation(notice.reservation_id)"
            >
              查看关联预约 #{{ notice.reservation_id }}
            </button>
          </li>
        </ul>
      </section>
      <p v-if="result.reservations.length === 0" role="status">
        暂无预约记录。
      </p>
      <template v-else>
        <p class="reservation-count" role="status">
          共 {{ result.reservations.length }} 条本人预约，所有时间均为北京时间。
        </p>
        <div class="table-scroll">
          <table>
            <caption>
              本人整室与设备预约
            </caption>
            <thead>
              <tr>
                <th scope="col">预约与资源</th>
                <th scope="col">时间</th>
                <th scope="col">状态</th>
                <th scope="col">处理结果</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in result.reservations" :key="item.id">
                <th scope="row">
                  <button
                    :disabled="detailLoading || registering"
                    @click="openReservation(item.id)"
                  >
                    查看预约 #{{ item.id }}
                  </button>
                  <strong>{{ item.resource.name }}</strong>
                  <small
                    >{{
                      item.resource.type === 'laboratory'
                        ? '整室预约'
                        : '设备预约'
                    }}
                    · {{ item.resource.code }}</small
                  >
                  <small>{{ item.resource.laboratory.name }}</small>
                  <button
                    v-if="item.can_cancel"
                    class="cancel-link"
                    :disabled="detailLoading || cancelling || registering"
                    :aria-label="`取消预约 #${item.id}`"
                    @click="beginCancel(item)"
                  >
                    取消预约
                  </button>
                  <small v-else-if="item.status === 'confirmed'">{{
                    item.cancellation_block_reason
                  }}</small>
                </th>
                <td data-label="预约时间">
                  <div class="cell-content">
                    {{ item.date }}<br />{{ item.start_time }}—{{
                      item.end_time
                    }}
                  </div>
                </td>
                <td
                  data-label="状态"
                  :class="
                    item.status === 'cancelled' ? 'cancelled' : 'confirmed'
                  "
                >
                  <span class="cell-content">{{
                    item.status === 'cancelled' ? '已取消' : '已确认'
                  }}</span>
                </td>
                <td data-label="处理结果">
                  <div class="cell-content">
                    <template v-if="item.cancellation">
                      {{
                        item.cancellation.source
                          ? sources[item.cancellation.source]
                          : '取消来源未记录'
                      }}
                      <p>{{ item.cancellation.reason || '取消原因未记录' }}</p>
                      <small
                        >取消时间：{{
                          item.cancellation.cancelled_at || '未记录'
                        }}</small
                      >
                    </template>
                    <template v-else>{{
                      item.handover_pending ? '有待接收交接' : '预约已确认'
                    }}</template>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </template>
    <p v-if="rescheduleNotice" class="success" role="status">
      {{ rescheduleNotice }}
    </p>
    <p v-if="detailLoading" role="status">正在读取预约详情…</p>
    <p v-if="detailError" class="error" role="alert">{{ detailError }}</p>
    <section
      v-if="selected"
      ref="reservationDetail"
      class="reservation-detail"
      aria-label="本人预约详情"
      tabindex="-1"
    >
      <h3>预约 #{{ selected.id }} · {{ selected.resource.name }}</h3>
      <p>
        {{ selected.resource.type === 'laboratory' ? '整室预约' : '设备预约' }}
        · {{ selected.resource.code }}
      </p>
      <p>
        所属实验室：{{ selected.resource.laboratory.name }}；地点：{{
          selected.resource.location || '未填写'
        }}
      </p>
      <p>
        {{ selected.date }} {{ selected.start_time }}—{{
          selected.end_time
        }}（北京时间）
      </p>
      <template v-if="selected.resource.type === 'laboratory'">
        <p>实验用途：{{ selected.purpose || '未记录' }}</p>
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
        </p>
      </template>
      <p>状态：{{ selected.status === 'cancelled' ? '已取消' : '已确认' }}</p>
      <button
        v-if="selected.can_cancel"
        :disabled="cancelling || registering"
        @click="beginReschedule"
      >
        调整预约时间
      </button>
      <button
        v-if="selected.can_cancel"
        class="cancel-link"
        :disabled="cancelling || registering"
        @click="beginCancel(selected)"
      >
        取消这项预约
      </button>
      <p v-else-if="selected.status === 'confirmed'" class="muted">
        {{ selected.cancellation_block_reason }}
      </p>
      <template v-if="selected.cancellation">
        <p>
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
      </template>
      <IncomingHandover
        v-if="selected.status === 'confirmed'"
        :key="selected.id"
        :reservation-id="selected.id"
        @received="refreshAfterUsage"
      />
      <UsageRegistration
        :reservation="selected"
        :user="user"
        @registered="refreshAfterUsage"
        @busy="registering = $event"
      />
      <button :disabled="registering" @click="selected = null">收起详情</button>
    </section>
    <dialog
      ref="cancelDialog"
      class="cancel-dialog"
      aria-labelledby="cancel-dialog-heading"
      @cancel="onCancelDialog"
      @close="pendingCancel = null"
    >
      <form v-if="pendingCancel" @submit.prevent="submitCancellation">
        <h3 id="cancel-dialog-heading">取消预约 #{{ pendingCancel.id }}？</h3>
        <p>
          <strong>{{ pendingCancel.resource.name }}</strong
          ><br />{{ pendingCancel.date }} {{ pendingCancel.start_time }}—{{
            pendingCancel.end_time
          }}（北京时间）
        </p>
        <p class="muted">
          {{
            pendingCancel.resource.type === 'laboratory'
              ? '取消后将释放整间实验室及室内设备的预约占用。'
              : '取消后将释放这台设备的预约占用。'
          }}预约和取消记录仍会保留。
        </p>
        <label for="cancel-reason">取消原因（选填）</label>
        <textarea
          id="cancel-reason"
          v-model="cancelReason"
          :disabled="cancelling"
          rows="3"
          placeholder="例如：实验安排调整"
          autofocus
        ></textarea>
        <p v-if="cancelError" class="error" role="alert">{{ cancelError }}</p>
        <div class="cancel-actions">
          <button
            type="button"
            :disabled="cancelling"
            @click="cancelDialog?.close()"
          >
            保留预约</button
          ><button class="danger-button" type="submit" :disabled="cancelling">
            {{ cancelling ? '正在取消…' : '确认取消' }}
          </button>
        </div>
      </form>
    </dialog>
  </section>
</template>
