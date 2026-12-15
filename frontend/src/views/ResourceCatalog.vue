<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { listLaboratories, searchResources } from '../api/resources'
import type { LaboratoryOption, Resource } from '../types/resources'
import ResourceDetailView from './ResourceDetailView.vue'
import AppIcon from '../components/AppIcon.vue'

defineProps<{ canBookEquipment: boolean; studentCatalog: boolean }>()

const laboratories = ref<LaboratoryOption[]>([])
const resources = ref<Resource[]>([])
const laboratoryId = ref('')
const name = ref('')
const loading = ref(true)
const errorMessage = ref('')
const selectedResource = ref<Resource | null>(null)
const kind = ref<'all' | 'laboratory' | 'equipment'>('all')
const searchInput = ref<HTMLInputElement | null>(null)
let requestedFocus = false
const visibleResources = computed(() =>
  resources.value.filter(
    (resource) => kind.value === 'all' || resource.type === kind.value,
  ),
)
function changeKind(value: Resource['type'] | 'all') {
  kind.value = value
  selectedResource.value = null
}
function focusSearch() {
  requestedFocus = true
  if (!loading.value) {
    searchInput.value?.focus()
    requestedFocus = false
  }
}
defineExpose({ focusSearch })

async function search() {
  loading.value = true
  errorMessage.value = ''
  resources.value = []
  selectedResource.value = null
  try {
    const [options, results] = await Promise.all([
      listLaboratories(),
      searchResources({ laboratoryId: laboratoryId.value, name: name.value }),
    ])
    laboratories.value = options
    resources.value = results
  } catch (error) {
    errorMessage.value =
      error instanceof Error ? error.message : '资源查询失败，请稍后重试。'
  } finally {
    loading.value = false
    if (requestedFocus) {
      await nextTick()
      searchInput.value?.focus()
      requestedFocus = false
    }
  }
}

async function reset() {
  laboratoryId.value = ''
  name.value = ''
  kind.value = 'all'
  await search()
}

function statusLabel(resource: Resource): string {
  if (resource.status === 'active') return '正常'
  return resource.type === 'laboratory' ? '已关闭' : '已停用'
}

onMounted(search)
</script>

<template>
  <section class="resource-catalog" aria-labelledby="catalog-heading">
    <header class="catalog-heading">
      <div>
        <h2 id="catalog-heading">找到合适的实验资源</h2>
        <p v-if="studentCatalog">显示你有权预约的实验室和设备。</p>
        <p v-else>查看场地、设备与运行状态，安排使用时间。</p>
      </div>
      <span v-if="!loading && !errorMessage" class="count-label"
        >{{ visibleResources.length }} 项资源</span
      >
    </header>
    <nav class="feed-tabs" aria-label="资源类型">
      <button :aria-pressed="kind === 'all'" @click="changeKind('all')">
        全部资源</button
      ><button
        :aria-pressed="kind === 'laboratory'"
        @click="changeKind('laboratory')"
      >
        实验室</button
      ><button
        :aria-pressed="kind === 'equipment'"
        @click="changeKind('equipment')"
      >
        设备
      </button>
    </nav>
    <form class="resource-filters" @submit.prevent="search">
      <fieldset :disabled="loading">
        <label class="visually-hidden" for="resource-name">资源名称</label>
        <div class="search-field">
          <AppIcon name="search" /><input
            id="resource-name"
            ref="searchInput"
            v-model="name"
            type="search"
            placeholder="搜索场地或设备名称"
          />
        </div>
        <button class="dark-button" type="submit">查询</button>
        <div class="filter-bottom">
          <label class="visually-hidden" for="resource-laboratory">实验室</label
          ><select
            id="resource-laboratory"
            v-model="laboratoryId"
            @change="search"
          >
            <option value="">全部实验室</option>
            <option v-for="lab in laboratories" :key="lab.id" :value="lab.id">
              {{ lab.code }} · {{ lab.name }}
            </option></select
          ><button type="button" class="text-button" @click="reset">
            重置筛选
          </button>
        </div>
      </fieldset>
    </form>
    <p v-if="loading" class="state-message" role="status">正在查询资源…</p>
    <p v-else-if="errorMessage" class="catalog-error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else
      ><p
        v-if="visibleResources.length === 0"
        class="state-message"
        role="status"
      >
        未找到符合条件的场地或设备，请调整筛选条件。
      </p>
      <ul v-else class="resource-feed" aria-label="场地与设备查询结果">
        <li
          v-for="resource in visibleResources"
          :key="`${resource.type}-${resource.id}`"
        >
          <article class="resource-row">
            <span class="avatar resource-avatar"
              ><AppIcon
                :name="resource.type === 'laboratory' ? 'lab' : 'equipment'"
            /></span>
            <div class="resource-copy">
              <div class="resource-head">
                <div>
                  <button
                    class="resource-title"
                    @click="selectedResource = resource"
                  >
                    {{ resource.name }}
                  </button>
                  <p class="resource-meta">
                    {{ resource.type === 'laboratory' ? '实验室' : '设备' }} ·
                    <template v-if="resource.type === 'equipment'"
                      >{{ resource.laboratory.name }}（{{
                        resource.laboratory.code
                      }}） · </template
                    >{{ resource.code }}
                  </p>
                </div>
                <span
                  class="status-pill"
                  :class="resource.status === 'active' ? 'active' : 'disabled'"
                  >{{ statusLabel(resource) }}</span
                >
              </div>
              <p class="resource-purpose">
                {{ resource.purpose || '用途未填写' }}
              </p>
              <p
                v-if="
                  resource.type === 'equipment' &&
                  resource.laboratory.status === 'disabled'
                "
                class="lab-closed-note"
              >
                所属实验室已关闭
              </p>
              <div class="resource-foot">
                <span class="resource-place"
                  ><AppIcon name="pin" /><span>{{
                    resource.location || '地点未填写'
                  }}</span></span
                ><button
                  class="text-button"
                  :aria-label="`查看${resource.name}详情与时段`"
                  @click="selectedResource = resource"
                >
                  查看时段<AppIcon name="arrow" />
                </button>
              </div>
            </div>
          </article>
          <ResourceDetailView
            v-if="
              selectedResource?.type === resource.type &&
              selectedResource.id === resource.id
            "
            :key="`${resource.type}-${resource.id}`"
            :resource="selectedResource"
            :can-book-equipment="canBookEquipment"
            @close="selectedResource = null"
          />
        </li>
      </ul>
    </template>
  </section>
</template>
