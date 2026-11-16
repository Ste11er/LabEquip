<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import {
  HandoverRequestError,
  loadChecklist,
  saveChecklist,
} from '../api/handover'
import type { UsageChecklist } from '../types/usage'
import { checklistInput } from './usageHandover'

const props = defineProps<{ labId: string }>()
const emit = defineEmits<{ busy: [value: boolean] }>()
const config = ref<UsageChecklist | null>(null)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const mustRead = ref(false)
let nextId = 1
async function read() {
  busy.value = true
  emit('busy', true)
  error.value = ''
  notice.value = ''
  try {
    config.value = await loadChecklist(props.labId)
    mustRead.value = false
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '检查项读取失败。'
    mustRead.value = true
  } finally {
    busy.value = false
    emit('busy', false)
  }
}
function add() {
  if (!config.value) return
  let id: string
  do {
    id = `check_${nextId++}`
  } while (config.value.items.some((item) => item.id === id))
  config.value.items.push({
    id,
    label: '',
    kind: 'text',
    required: false,
    photo_required: false,
  })
}
function move(index: number, offset: number) {
  if (!config.value) return
  const items = config.value.items
  const [item] = items.splice(index, 1)
  items.splice(index + offset, 0, item!)
}
async function save() {
  if (!config.value || busy.value || mustRead.value) return
  let input
  error.value = ''
  notice.value = ''
  try {
    input = checklistInput(config.value)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '请检查配置。'
    return
  }
  busy.value = true
  emit('busy', true)
  try {
    const result = await saveChecklist(props.labId, input)
    config.value = result.checklist
    notice.value = result.message
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '配置保存失败。'
    mustRead.value = !(
      cause instanceof HandoverRequestError && cause.status === 400
    )
  } finally {
    busy.value = false
    emit('busy', false)
  }
}
onMounted(read)
onUnmounted(() => emit('busy', false))
</script>

<template>
  <section class="checklist-page" aria-labelledby="checklist-heading">
    <header class="handover-header">
      <div>
        <h3 id="checklist-heading">结束检查项配置</h3>
        <p class="muted">为本实验室配置归还时的检查要求。</p>
      </div>
      <button :disabled="busy" @click="read">重新读取检查项</button>
    </header>
    <p>
      设备状况、环境恢复和异常说明为固定必填项。可按需要添加持续运行设备检查、钥匙或物品交接等要求。
    </p>
    <p v-if="busy" role="status">正在处理检查项…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="success" role="status">{{ notice }}</p>
    <p v-if="mustRead" class="usage-blocked">
      请重新读取当前配置后再编辑保存。重新读取会替换本页尚未保存的编辑。
    </p>
    <form v-if="config" class="handover-form" @submit.prevent="save">
      <fieldset :disabled="busy || mustRead">
        <legend>当前版本 {{ config.revision }}</legend>
        <p v-if="!config.items.length" class="muted">尚无附加检查项。</p>
        <article
          v-for="(item, index) in config.items"
          :key="item.id"
          class="checklist-editor"
        >
          <h4>检查项 {{ index + 1 }}</h4>
          <label :for="`check-label-${item.id}`"
            >检查项名称<input
              :id="`check-label-${item.id}`"
              v-model="item.label"
              required
              maxlength="200"
              placeholder="例如：持续运行设备保持规定状态"
          /></label>
          <label :for="`check-kind-${item.id}`"
            >回答方式<select :id="`check-kind-${item.id}`" v-model="item.kind">
              <option value="text">文字说明</option>
              <option value="boolean">是／否</option>
            </select></label
          >
          <div class="checklist-options">
            <label class="handover-choice"
              ><input v-model="item.required" type="checkbox" /><span
                >必须回答</span
              ></label
            ><label class="handover-choice"
              ><input v-model="item.photo_required" type="checkbox" /><span
                >必须附照片</span
              ></label
            >
          </div>
          <div class="checklist-actions">
            <button
              type="button"
              :disabled="index === 0"
              :aria-label="`上移检查项 ${index + 1}`"
              @click="move(index, -1)"
            >
              上移</button
            ><button
              type="button"
              :disabled="index === config.items.length - 1"
              :aria-label="`下移检查项 ${index + 1}`"
              @click="move(index, 1)"
            >
              下移</button
            ><button
              type="button"
              :aria-label="`移除检查项 ${index + 1}`"
              @click="config.items.splice(index, 1)"
            >
              移除
            </button>
          </div>
        </article>
        <button
          type="button"
          :disabled="config.items.length >= 50"
          @click="add"
        >
          添加检查项
        </button>
        <p class="muted">
          最多 50
          项。配置更新后，尚未提交的使用需按新要求填写；已提交的历史检查内容保持原样。
        </p>
        <button class="primary" type="submit">保存检查项</button>
      </fieldset>
    </form>
  </section>
</template>
