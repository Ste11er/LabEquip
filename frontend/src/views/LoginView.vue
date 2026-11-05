<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import {
  currentUser,
  loginStudent,
  loginLocal,
  logout,
  verifyStudent,
  managedLabs,
  managedLab,
} from '../api/auth'
import type { AuthenticatedUser, ManagedLab } from '../types/auth'
import ResourceCatalog from './ResourceCatalog.vue'
import MyReservationsView from './MyReservationsView.vue'
import AppIcon from '../components/AppIcon.vue'

const user = ref<AuthenticatedUser | null>(null)
const mode = ref<'student' | 'local'>('student')
const account = ref('')
const password = ref('')
const code = ref('')
const stage = ref<'password' | 'sms'>('password')
const busy = ref(false)
const checking = ref(true)
const errorMessage = ref('')
const labs = ref<ManagedLab[]>([])
const selectedLab = ref<ManagedLab | null>(null)
const currentView = ref<
  'resources' | 'reservations' | 'management' | 'account'
>('resources')
const roleName = computed(() =>
  user.value?.role === 'administrator'
    ? '实验室管理员'
    : user.value?.role === 'teacher'
      ? '教师'
      : '学生',
)

function showError(error: unknown) {
  errorMessage.value =
    error instanceof Error ? error.message : '操作失败，请稍后重试。'
}

async function applyUser(value: AuthenticatedUser | null) {
  user.value = value
  currentView.value = 'resources'
  labs.value = []
  selectedLab.value = null
  if (value?.role === 'administrator') labs.value = await managedLabs()
}

async function submit() {
  if (busy.value) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result =
      mode.value === 'local'
        ? await loginLocal(account.value.trim(), password.value)
        : stage.value === 'sms'
          ? await verifyStudent(code.value.trim())
          : await loginStudent(account.value.trim(), password.value)
    if (result.status === 'mfa_required') {
      stage.value = 'sms'
    } else {
      stage.value = 'password'
      await applyUser(result.user)
    }
  } catch (error) {
    showError(error)
    stage.value = 'password'
  } finally {
    password.value = ''
    code.value = ''
    busy.value = false
  }
}

async function signOut() {
  busy.value = true
  errorMessage.value = ''
  try {
    await logout()
    await applyUser(null)
    stage.value = 'password'
    code.value = ''
    password.value = ''
  } catch (error) {
    showError(error)
  } finally {
    busy.value = false
  }
}

async function switchMode(value: 'student' | 'local') {
  if (value === mode.value || busy.value) return
  if (stage.value === 'sms') {
    await signOut()
    if (errorMessage.value) return
  }
  mode.value = value
  stage.value = 'password'
  account.value = ''
  password.value = ''
  code.value = ''
  errorMessage.value = ''
}

async function openLab(id: string) {
  busy.value = true
  errorMessage.value = ''
  selectedLab.value = null
  try {
    selectedLab.value = await managedLab(id)
  } catch (error) {
    showError(error)
  } finally {
    busy.value = false
  }
}

const catalog = ref<InstanceType<typeof ResourceCatalog> | null>(null)
const navigation = computed(() => [
  { view: 'resources' as const, label: '资源', icon: 'search' as const },
  user.value?.role === 'administrator'
    ? { view: 'management' as const, label: '实验室', icon: 'lab' as const }
    : {
        view: 'reservations' as const,
        label: '我的预约',
        icon: 'calendar' as const,
      },
  { view: 'account' as const, label: '账户', icon: 'user' as const },
])
const pageTitle = computed(
  () =>
    ({
      resources: '探索实验资源',
      reservations: '我的预约',
      management: '我的实验室',
      account: '我的账户',
    })[currentView.value],
)
const accountLabel = computed(() =>
  !user.value
    ? ''
    : user.value.role === 'student'
      ? user.value.campus_id
      : user.value.account,
)
async function startBooking() {
  currentView.value = 'resources'
  await nextTick()
  catalog.value?.focusSearch()
}

onMounted(async () => {
  try {
    await applyUser(await currentUser())
  } catch (error) {
    showError(error)
  } finally {
    checking.value = false
  }
})
</script>

<template>
  <div v-if="user && !checking" class="app-shell">
    <aside class="app-sidebar">
      <button
        class="brand-button"
        aria-label="实验室与设备管理系统首页"
        @click="currentView = 'resources'"
      >
        <span class="brand-mark"><AppIcon name="lab" /></span>
        <span><strong>实验室</strong><small>场地 · 设备 · 预约</small></span>
      </button>
      <nav class="side-navigation" aria-label="功能导航">
        <button
          v-for="item in navigation"
          :key="item.view"
          :aria-current="currentView === item.view ? 'page' : undefined"
          @click="currentView = item.view"
        >
          <AppIcon :name="item.icon" />{{ item.label }}
        </button>
      </nav>
      <button
        v-if="user.role !== 'administrator'"
        class="side-booking primary"
        @click="startBooking"
      >
        <AppIcon name="plus" />预约设备
      </button>
      <button class="sidebar-account" @click="currentView = 'account'">
        <span class="avatar">{{ user.name.slice(0, 1) }}</span
        ><span
          ><strong>{{ user.name }}</strong
          ><small>{{ roleName }} · {{ accountLabel }}</small></span
        >
      </button>
    </aside>
    <main class="main-feed">
      <header class="app-topbar">
        <button
          class="avatar topbar-avatar"
          aria-label="打开我的账户"
          @click="currentView = 'account'"
        >
          {{ user.name.slice(0, 1) }}
        </button>
        <div>
          <h1>{{ pageTitle }}</h1>
          <p>实验室与设备管理系统</p>
        </div>
        <span class="role-label">{{ roleName }}</span>
      </header>
      <p v-if="errorMessage" class="error page-error" role="alert">
        {{ errorMessage }}
      </p>
      <ResourceCatalog
        v-if="currentView === 'resources'"
        ref="catalog"
        :can-book-equipment="user.role !== 'administrator'"
      />
      <MyReservationsView
        v-else-if="
          currentView === 'reservations' && user.role !== 'administrator'
        "
      />
      <section
        v-else-if="
          currentView === 'management' && user.role === 'administrator'
        "
        class="management-page"
        aria-label="管理实验室"
      >
        <h2>我管理的实验室</h2>
        <p>查看已分配的实验室与管理范围。</p>
        <p v-if="labs.length === 0" role="status">
          尚未分配管理实验室，请联系项目负责人配置。
        </p>
        <ul class="managed-labs">
          <li v-for="lab in labs" :key="lab.id">
            <span class="avatar"><AppIcon name="lab" /></span
            ><span class="lab-info"
              ><strong>{{ lab.name }}</strong
              ><small>{{ lab.code }}</small></span
            ><button :disabled="busy" @click="openLab(lab.id)">查看详情</button>
          </li>
        </ul>
        <section
          v-if="selectedLab"
          class="managed-detail"
          aria-label="管理实验室详情"
        >
          <h3>{{ selectedLab.name }}</h3>
          <p>实验室编号：{{ selectedLab.code }}</p>
          <span class="role-label">已授权管理</span>
        </section>
      </section>
      <section
        v-else-if="currentView === 'account'"
        class="account-page"
        aria-label="我的账户"
      >
        <div class="account-hero">
          <span class="avatar">{{ user.name.slice(0, 1) }}</span>
          <h2>{{ user.name }}</h2>
          <p>@{{ accountLabel }}</p>
        </div>
        <dl class="account-facts">
          <div>
            <dt>身份</dt>
            <dd>{{ roleName }}</dd>
          </div>
          <div>
            <dt>{{ user.role === 'student' ? '学号' : '账号' }}</dt>
            <dd>{{ accountLabel }}</dd>
          </div>
          <div>
            <dt>姓名</dt>
            <dd>{{ user.name }}</dd>
          </div>
          <div v-if="user.role === 'administrator'">
            <dt>管理范围</dt>
            <dd>{{ labs.length }} 间实验室</dd>
          </div>
        </dl>
        <button class="signout-button" :disabled="busy" @click="signOut">
          <AppIcon name="logout" />退出登录
        </button>
      </section>
    </main>
    <button
      v-if="user.role !== 'administrator' && currentView !== 'account'"
      class="floating-booking"
      aria-label="预约设备，搜索实验资源"
      @click="startBooking"
    >
      <AppIcon name="plus" />预约
    </button>
    <nav class="bottom-navigation" aria-label="底部功能导航">
      <button
        v-for="item in navigation"
        :key="item.view"
        :aria-current="currentView === item.view ? 'page' : undefined"
        @click="currentView = item.view"
      >
        <AppIcon :name="item.icon" /><span>{{ item.label }}</span>
      </button>
    </nav>
  </div>
  <main v-else class="login-page">
    <div class="login-brand">
      <span class="brand-mark"><AppIcon name="lab" /></span>实验室与设备管理系统
    </div>
    <p v-if="checking" class="state-message" role="status">正在读取登录状态…</p>
    <div v-else class="login-layout">
      <section class="login-welcome">
        <AppIcon name="lab" class="welcome-mark" />
        <h1>你的实验，<br />从这里开始。</h1>
        <p>跨实验室查询场地与设备，安排每一次实验。</p>
      </section>
      <section class="login-card" aria-label="账号登录">
        <h2>{{ stage === 'sms' ? '验证你的身份' : '欢迎回来' }}</h2>
        <p class="login-subtitle">登录后查询资源与使用安排</p>
        <nav class="feed-tabs" aria-label="登录入口">
          <button
            :disabled="busy"
            :aria-pressed="mode === 'student'"
            @click="switchMode('student')"
          >
            学生</button
          ><button
            :disabled="busy"
            :aria-pressed="mode === 'local'"
            @click="switchMode('local')"
          >
            教师与管理员
          </button>
        </nav>
        <form class="login-form" @submit.prevent="submit">
          <fieldset :disabled="busy">
            <template v-if="stage === 'password'"
              ><label for="account">{{
                mode === 'student' ? '校园账号' : '本地账号'
              }}</label
              ><input
                id="account"
                v-model="account"
                autocomplete="username"
                :placeholder="
                  mode === 'student' ? '输入校园账号' : '输入预建账号'
                "
                required /><label for="password">{{
                mode === 'student' ? '校园密码' : '密码'
              }}</label
              ><input
                id="password"
                v-model="password"
                type="password"
                autocomplete="current-password"
                placeholder="输入密码"
                required
            /></template>
            <template v-else
              ><p class="sms-hint" role="status">
                验证码已发送至校园账号绑定的手机，请在 5 分钟内完成验证。
              </p>
              <label for="code">短信验证码</label
              ><input
                id="code"
                v-model="code"
                inputmode="numeric"
                autocomplete="one-time-code"
                placeholder="输入短信验证码"
                required
            /></template>
            <button class="dark-button" type="submit">
              {{
                busy ? '正在验证…' : stage === 'sms' ? '验证并登录' : '登录'
              }}</button
            ><button
              v-if="stage === 'sms'"
              type="button"
              class="secondary"
              @click="signOut"
            >
              返回账号登录
            </button>
          </fieldset>
        </form>
        <p v-if="errorMessage" class="login-error" role="alert">
          {{ errorMessage }}
        </p>
        <p class="login-footnote">
          {{
            mode === 'student'
              ? '使用校园账号完成身份认证'
              : '使用项目预建账号，身份由账号确定'
          }}
        </p>
      </section>
    </div>
  </main>
</template>
