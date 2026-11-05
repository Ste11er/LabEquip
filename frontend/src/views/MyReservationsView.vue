<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { myReservation, myReservations } from '../api/resources'
import type { MyReservation, MyReservationsResult } from '../types/resources'

const result = ref<MyReservationsResult | null>(null)
const loading = ref(true)
const detailLoading = ref(false)
const errorMessage = ref('')
const detailError = ref('')
const selected = ref<MyReservation | null>(null)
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
  } catch (error) {
    detailError.value =
      error instanceof Error ? error.message : '预约详情查询失败。'
  } finally {
    detailLoading.value = false
  }
}

onMounted(refresh)
</script>

<template>
  <section class="my-reservations" aria-labelledby="my-reservations-heading">
    <header>
      <h2 id="my-reservations-heading">我的预约与处理结果</h2>
      <button :disabled="loading || detailLoading" @click="refresh">
        刷新记录
      </button>
    </header>
    <p v-if="loading" role="status">正在读取本人预约…</p>
    <p v-else-if="errorMessage" class="error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else-if="result">
      <section
        v-if="result.notifications.length"
        class="notifications"
        aria-label="系统取消通知"
      >
        <h3>系统取消通知</h3>
        <ul>
          <li
            v-for="notice in result.notifications"
            :key="notice.reservation_id"
          >
            <p>
              预约 #{{ notice.reservation_id }} 已被系统取消：{{
                notice.resource_name
              }}，{{ notice.date }} {{ notice.start_time }}—{{
                notice.end_time
              }}。
            </p>
            <p>原因：{{ notice.reason || '取消原因未记录' }}</p>
            <p>取消时间：{{ notice.cancelled_at || '未记录' }}（北京时间）</p>
            <button
              :disabled="detailLoading"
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
        <p role="status">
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
                    :disabled="detailLoading"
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
                </th>
                <td>
                  {{ item.date }}<br />{{ item.start_time }}—{{ item.end_time }}
                </td>
                <td
                  :class="
                    item.status === 'cancelled' ? 'cancelled' : 'confirmed'
                  "
                >
                  {{ item.status === 'cancelled' ? '已取消' : '已确认' }}
                </td>
                <td>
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
                  <template v-else>预约已确认</template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </template>
    <p v-if="detailLoading" role="status">正在读取预约详情…</p>
    <p v-if="detailError" class="error" role="alert">{{ detailError }}</p>
    <section
      v-if="selected"
      class="reservation-detail"
      aria-label="本人预约详情"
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
      <p>状态：{{ selected.status === 'cancelled' ? '已取消' : '已确认' }}</p>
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
      <button @click="selected = null">收起详情</button>
    </section>
  </section>
</template>

<style scoped>
.my-reservations {
  margin-top: 28px;
  line-height: 1.6;
}
header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
button {
  padding: 10px 12px;
  border: 1px solid #94a3b8;
  border-radius: 6px;
  background: white;
  color: #1e40af;
  font: inherit;
  cursor: pointer;
}
button:disabled {
  opacity: 0.6;
  cursor: wait;
}
.notifications {
  border: 1px solid #f59e0b;
  background: #fffbeb;
  border-radius: 8px;
  padding: 16px;
}
.notifications ul {
  padding-left: 20px;
}
.notifications li + li {
  border-top: 1px solid #fcd34d;
  margin-top: 16px;
  padding-top: 8px;
}
.table-scroll {
  overflow-x: auto;
}
table {
  border-collapse: collapse;
  width: 100%;
  text-align: left;
}
caption {
  text-align: left;
  font-weight: 600;
  margin-bottom: 10px;
}
th,
td {
  padding: 14px 12px;
  border-bottom: 1px solid #e2e8f0;
  vertical-align: top;
  min-width: 100px;
  overflow-wrap: anywhere;
}
thead {
  background: #e2e8f0;
}
tbody th {
  font-weight: 400;
  min-width: 190px;
}
strong,
small {
  display: block;
  margin-top: 6px;
}
small {
  color: #475569;
}
.confirmed {
  color: #166534;
}
.cancelled,
.error {
  color: #b91c1c;
}
.reservation-detail {
  border: 1px solid #94a3b8;
  border-radius: 8px;
  margin-top: 24px;
  padding: 16px;
  background: white;
}
</style>
