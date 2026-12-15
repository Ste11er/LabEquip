<script setup lang="ts">
import { computed } from 'vue'
import { usagePhotoUrl } from '../api/handover'
import type { UsageRecord, UsageAttachment } from '../types/usage'
import { usageStatusLabel } from './usageHandover'
const props = defineProps<{
  usage: UsageRecord
  attachments: UsageAttachment[]
}>()
const saved = computed(() => props.usage.end_checks)
const savedPhotos = computed(() =>
  props.attachments.filter((photo) =>
    saved.value?.attachment_ids.includes(photo.id),
  ),
)
</script>
<template>
  <article class="handover-receipt" aria-label="已保存的结束检查">
    <p class="handover-status">
      <strong>{{ usageStatusLabel(usage) }}</strong>
    </p>
    <p v-if="usage.status === 'pending_acceptance'" class="muted">
      结束记录已保存，等待管理员验收。
    </p>
    <dl class="handover-facts">
      <div>
        <dt>实际结束</dt>
        <dd>{{ usage.ended_at || '未记录' }}</dd>
      </div>
      <div>
        <dt>提交时间</dt>
        <dd>{{ usage.submitted_at || '未记录' }}</dd>
      </div>
      <div>
        <dt>提交人</dt>
        <dd>{{ usage.submitted_by?.name || '未记录' }}</dd>
      </div>
    </dl>
    <dl v-if="usage.handover" class="handover-facts">
      <div>
        <dt>交接对象</dt>
        <dd>
          {{ usage.handover.recipient.name }}（{{
            usage.handover.recipient.account
          }}）
        </dd>
      </div>
      <div>
        <dt>交出确认</dt>
        <dd>{{ usage.handover.sender.name }} · {{ usage.handover.sent_at }}</dd>
      </div>
      <div>
        <dt>接收确认</dt>
        <dd>{{ usage.handover.received_at || '等待确认' }}</dd>
      </div>
    </dl>
    <template v-if="saved">
      <dl class="handover-facts">
        <div>
          <dt>设备状况</dt>
          <dd>{{ saved.equipment_condition }}</dd>
        </div>
        <div>
          <dt>环境恢复</dt>
          <dd>{{ saved.environment_restoration }}</dd>
        </div>
        <div>
          <dt>异常说明</dt>
          <dd>{{ saved.anomalies }}</dd>
        </div>
        <div>
          <dt>物品交接</dt>
          <dd>{{ saved.item_handover || '未填写' }}</dd>
        </div>
      </dl>
      <h5>本次提交的检查内容</h5>
      <p class="muted">
        保存时的检查要求 · 版本 {{ saved.checklist_revision }}
      </p>
      <p v-if="!saved.checks.length" class="muted">本次没有附加检查项。</p>
      <dl class="handover-facts">
        <div v-for="item in saved.checks" :key="item.id">
          <dt>
            {{ item.label
            }}<small
              >{{ item.required ? '必填' : '选填'
              }}{{ item.photo_required ? ' · 须附照片' : '' }}</small
            >
          </dt>
          <dd>
            {{
              item.value === null
                ? '未填写'
                : item.value === true
                  ? '是'
                  : item.value === false
                    ? '否'
                    : item.value
            }}
            <ul v-if="item.attachment_ids.length">
              <li v-for="id in item.attachment_ids" :key="id">
                <a :href="usagePhotoUrl(id)" target="_blank" rel="noopener">{{
                  attachments.find((photo) => photo.id === id)?.name ||
                  '查看检查照片'
                }}</a>
              </li>
            </ul>
          </dd>
        </div>
      </dl>
      <div
        v-if="savedPhotos.length"
        class="handover-photos"
        aria-label="已提交照片"
      >
        <a
          v-for="photo in savedPhotos"
          :key="photo.id"
          :href="usagePhotoUrl(photo.id)"
          target="_blank"
          rel="noopener"
          ><img
            :src="usagePhotoUrl(photo.id)"
            :alt="photo.name"
            loading="lazy"
          /><span>{{ photo.name }}</span></a
        >
      </div>
    </template>
  </article>
</template>
