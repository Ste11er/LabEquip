<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { managedHandovers, saveReview, usageReview } from '../api/acceptance'
import { loadHandover } from '../api/handover'
import type {
  ManagedHandovers,
  ReviewDetail,
  ReviewInput,
  ReviewStatusFilter,
  Rectification,
} from '../types/acceptance'
import type { UsageAttachment } from '../types/usage'
import {
  acceptanceInput,
  canAccept,
  rectificationInput,
  rectificationStatusLabels,
  reviewBlockReason,
  reviewPersonKey,
  reviewRoleLabels,
} from './usageAcceptance'
import type { IssueDraft } from './usageAcceptance'
import { usageStatusLabels } from './usageHandover'
import EndCheckReceipt from './EndCheckReceipt.vue'
import ReviewHistory from './ReviewHistory.vue'

const props = defineProps<{ labId: string; initialReservationId?: string }>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const queue = ref<ManagedHandovers | null>(null)
const status = ref<ReviewStatusFilter>(
  props.initialReservationId ? '' : 'pending_acceptance',
)
const selectedId = ref('')
const detail = ref<ReviewDetail | null>(null)
const attachments = ref<UsageAttachment[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const needsRead = ref(false)
const choice = ref<'accept' | 'rectify'>('accept')
const opinion = ref('')
const drafts = ref<IssueDraft[]>([{ description: '', personKey: '' }])
const issueOpinions = ref<Record<string, string>>({})
const decisions = ref<Record<string, string>>({})
const newAssignees = ref<Record<string, string>>({})
const blocked = computed(() =>
  detail.value ? reviewBlockReason(detail.value) : '',
)
function resetForms() {
  opinion.value = ''
  drafts.value = [{ description: '', personKey: '' }]
  issueOpinions.value = {}
  decisions.value = {}
  newAssignees.value = {}
  choice.value = detail.value && canAccept(detail.value) ? 'accept' : 'rectify'
}
async function readQueue() {
  queue.value = await managedHandovers(props.labId, status.value)
}
async function refresh() {
  loading.value = true
  emit('busy', true)
  error.value = ''
  notice.value = ''
  detail.value = null
  selectedId.value = ''
  queue.value = null
  try {
    await readQueue()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '验收列表读取失败。'
  } finally {
    loading.value = false
    emit('busy', false)
  }
}
async function readDetail(id: string, clearNotice = true) {
  loading.value = true
  emit('busy', true)
  error.value = ''
  needsRead.value = true
  detail.value = null
  attachments.value = []
  selectedId.value = id
  if (clearNotice) notice.value = ''
  try {
    const [result, handover] = await Promise.all([
      usageReview(id),
      loadHandover(id),
    ])
    detail.value = result
    attachments.value = handover.attachments
    needsRead.value = false
    resetForms()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '验收详情读取失败。'
  } finally {
    loading.value = false
    emit('busy', false)
  }
}
async function persist(input: ReviewInput) {
  if (saving.value || loading.value || needsRead.value || !detail.value) return
  saving.value = true
  emit('busy', true)
  error.value = ''
  notice.value = ''
  try {
    const result = await saveReview(props.labId, selectedId.value, input)
    detail.value.review = result.review
    resetForms()
    notice.value = result.message
    try {
      await readQueue()
    } catch {
      notice.value += ' 列表暂时无法刷新，请稍后刷新验收列表。'
    }
  } catch (cause) {
    error.value =
      cause instanceof Error ? cause.message : '操作失败，请读取原记录。'
    const priorRevision = detail.value.review.usage.review_revision
    try {
      const current = await usageReview(selectedId.value)
      detail.value = current
      if (current.review.usage.review_revision !== priorRevision) {
        resetForms()
        notice.value = '已读取最新验收和整改记录，请核对结果后再操作。'
      }
      try {
        await readQueue()
      } catch {
        queue.value = null
      }
    } catch {
      needsRead.value = true
      detail.value = null
      error.value += ' 暂时无法核对结果，请先读取验收详情。'
    }
  } finally {
    saving.value = false
    emit('busy', false)
  }
}
function submit() {
  if (!detail.value || !queue.value) return
  try {
    void persist(
      acceptanceInput(
        detail.value,
        choice.value,
        opinion.value,
        drafts.value,
        queue.value.assignee_options,
      ),
    )
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请检查填写内容。'
  }
}
function handleIssue(issue: Rectification, action: 'assign' | 'recheck') {
  if (!detail.value || !queue.value) return
  try {
    void persist(
      rectificationInput(
        detail.value,
        issue,
        action,
        issueOpinions.value[issue.id] || '',
        action === 'assign'
          ? newAssignees.value[issue.id] || ''
          : decisions.value[issue.id] || '',
        queue.value.assignee_options,
      ),
    )
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请检查整改信息。'
  }
}
onMounted(async () => {
  await refresh()
  if (props.initialReservationId) await readDetail(props.initialReservationId)
})
onUnmounted(() => emit('busy', false))
</script>
<template>
  <section class="acceptance-page" aria-labelledby="acceptance-heading">
    <header class="handover-header">
      <div>
        <h3 id="acceptance-heading">验收与整改</h3>
        <p class="muted">所属实验室的交接记录 · 北京时间</p>
      </div>
      <button :disabled="loading || saving" @click="refresh">
        刷新验收列表
      </button>
    </header>
    <label class="review-filter" for="review-status"
      >交接状态<select
        id="review-status"
        v-model="status"
        :disabled="loading || saving"
        @change="refresh"
      >
        <option value="pending_acceptance">待验收</option>
        <option value="rectification">整改中</option>
        <option value="completed">交接完成</option>
        <option value="">全部已提交</option>
      </select></label
    >
    <p v-if="loading" role="status">正在读取验收信息…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="queue && !queue.handovers.length" class="muted">
      当前条件下没有交接记录。
    </p>
    <ul v-if="queue" class="review-queue" aria-label="所属实验室交接记录">
      <li v-for="item in queue.handovers" :key="item.usage.id">
        <div>
          <strong>{{ item.resource.name }}</strong>
          <p>
            {{ item.resource.code }} · 预约 #{{ item.usage.reservation_id }}
          </p>
          <p>
            {{ usageStatusLabels[item.usage.status] }} ·
            {{ item.usage.submitted_by?.name || '未记录负责人' }} ·
            {{ item.open_rectification_count }} 项未解决
          </p>
          <small
            >结束 {{ item.usage.ended_at }} · 提交
            {{ item.usage.submitted_at }}</small
          >
        </div>
        <button
          :disabled="loading || saving"
          @click="readDetail(item.usage.reservation_id)"
        >
          查看交接 #{{ item.usage.reservation_id }}
        </button>
      </li>
    </ul>
    <section v-if="selectedId" class="review-detail" aria-label="验收详情">
      <header class="handover-header">
        <h4>预约 #{{ selectedId }} 的交接</h4>
        <button :disabled="loading || saving" @click="readDetail(selectedId)">
          读取验收详情
        </button>
      </header>
      <template v-if="detail && !needsRead">
        <EndCheckReceipt
          :usage="detail.review.usage"
          :attachments="attachments"
        />
        <p v-if="detail.review.usage.completed_at" class="success">
          交接完成：{{ detail.review.usage.completed_at }} ·
          {{ detail.review.usage.completed_by?.name }}
        </p>
        <p v-if="blocked" class="usage-blocked" role="status">{{ blocked }}</p>
        <form
          v-if="!blocked && queue"
          class="handover-form review-main-form"
          @submit.prevent="submit"
        >
          <fieldset :disabled="saving || loading">
            <legend>
              {{
                detail.review.usage.status === 'pending_acceptance'
                  ? '验收结论'
                  : '新增整改'
              }}
            </legend>
            <label for="review-choice"
              >处理方式<select id="review-choice" v-model="choice">
                <option value="accept" :disabled="!canAccept(detail)">
                  验收通过
                </option>
                <option value="rectify">提出整改并分派</option>
              </select></label
            >
            <p v-if="!canAccept(detail)" class="muted">
              关联问题全部复查通过后才会完成交接。
            </p>
            <label for="review-opinion"
              >处理意见（必填）<textarea
                id="review-opinion"
                v-model="opinion"
                required
                maxlength="5000"
                rows="2"
              />
            </label>
            <template v-if="choice === 'rectify'">
              <article
                v-for="(draft, index) in drafts"
                :key="index"
                class="review-draft"
              >
                <label :for="`review-description-${index}`"
                  >整改问题 {{ index + 1
                  }}<textarea
                    :id="`review-description-${index}`"
                    v-model="draft.description"
                    required
                    maxlength="5000"
                    rows="2"
                  />
                </label>
                <label :for="`review-assignee-${index}`"
                  >责任人<select
                    :id="`review-assignee-${index}`"
                    v-model="draft.personKey"
                    required
                  >
                    <option value="" disabled>选择责任人</option>
                    <option
                      v-for="person in queue.assignee_options"
                      :key="reviewPersonKey(person)"
                      :value="reviewPersonKey(person)"
                    >
                      {{ person.name }} · {{ reviewRoleLabels[person.role] }} ·
                      {{ person.account }}
                    </option>
                  </select></label
                >
                <button
                  type="button"
                  :aria-label="`移除整改问题 ${index + 1}`"
                  @click="drafts.splice(index, 1)"
                >
                  移除问题
                </button>
              </article>
              <button
                type="button"
                :disabled="drafts.length >= 50"
                @click="drafts.push({ description: '', personKey: '' })"
              >
                添加整改问题
              </button>
            </template>
            <button class="primary" type="submit">
              {{
                saving
                  ? '正在保存…'
                  : choice === 'accept'
                    ? '确认验收通过'
                    : '分派整改'
              }}
            </button>
          </fieldset>
        </form>
        <section class="review-issues" aria-label="关联整改问题">
          <h4>关联整改（{{ detail.review.rectifications.length }}）</h4>
          <p v-if="!detail.review.rectifications.length" class="muted">
            尚无关联整改。
          </p>
          <article
            v-for="issue in detail.review.rectifications"
            :key="issue.id"
            class="review-issue"
          >
            <h5>整改 #{{ issue.id }} · {{ issue.description }}</h5>
            <p>
              <strong>{{ rectificationStatusLabels[issue.status] }}</strong> ·
              {{ issue.assignee.name }} · {{ issue.assignee.account }}
            </p>
            <p v-if="issue.result">处理结果：{{ issue.result }}</p>
            <small>最近更新 {{ issue.updated_at }}</small>
            <p v-if="issue.resolved_at">复查通过于 {{ issue.resolved_at }}</p>
            <template v-if="!blocked && issue.status !== 'resolved' && queue">
              <form
                v-if="issue.status === 'pending_review'"
                class="handover-form"
                @submit.prevent="handleIssue(issue, 'recheck')"
              >
                <fieldset :disabled="saving || loading">
                  <legend>复查整改 #{{ issue.id }}</legend>
                  <label :for="`recheck-decision-${issue.id}`"
                    >复查结论<select
                      :id="`recheck-decision-${issue.id}`"
                      v-model="decisions[issue.id]"
                      required
                    >
                      <option value="" disabled>请选择</option>
                      <option value="pass">复查通过</option>
                      <option value="fail">复查不通过，继续整改</option>
                    </select></label
                  ><label :for="`recheck-opinion-${issue.id}`"
                    >复查意见<textarea
                      :id="`recheck-opinion-${issue.id}`"
                      v-model="issueOpinions[issue.id]"
                      required
                      maxlength="5000"
                      rows="2"
                    /></label
                  ><button class="primary" type="submit">
                    提交复查 #{{ issue.id }}
                  </button>
                </fieldset>
              </form>
              <p v-else class="muted">等待责任人提交处理结果后复查。</p>
              <details class="review-reassign">
                <summary>重新分派整改 #{{ issue.id }}</summary>
                <form
                  class="handover-form"
                  @submit.prevent="handleIssue(issue, 'assign')"
                >
                  <fieldset :disabled="saving || loading">
                    <legend>重新分派</legend>
                    <label :for="`reassign-person-${issue.id}`"
                      >新责任人<select
                        :id="`reassign-person-${issue.id}`"
                        v-model="newAssignees[issue.id]"
                        required
                      >
                        <option value="" disabled>选择责任人</option>
                        <option
                          v-for="person in queue.assignee_options"
                          :key="reviewPersonKey(person)"
                          :value="reviewPersonKey(person)"
                        >
                          {{ person.name }} ·
                          {{ reviewRoleLabels[person.role] }} ·
                          {{ person.account }}
                        </option>
                      </select></label
                    ><label :for="`reassign-opinion-${issue.id}`"
                      >分派意见<textarea
                        :id="`reassign-opinion-${issue.id}`"
                        v-model="issueOpinions[issue.id]"
                        required
                        maxlength="5000"
                        rows="2"
                      />
                    </label>
                    <p class="muted">
                      重新分派后，新责任人须再次提交处理结果。
                    </p>
                    <button type="submit">确认重新分派 #{{ issue.id }}</button>
                  </fieldset>
                </form>
              </details>
            </template>
          </article>
        </section>
        <ReviewHistory :events="detail.review.history" />
      </template>
    </section>
  </section>
</template>
