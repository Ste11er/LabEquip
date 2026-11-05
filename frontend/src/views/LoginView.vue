<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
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
const currentView = ref<'resources' | 'reservations'>('resources')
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
  <main class="login-page" :class="{ 'signed-in': user }">
    <p class="eyebrow">实验室与设备管理系统</p>
    <h1>
      {{
        user
          ? roleName + '入口'
          : mode === 'student'
            ? '学生登录'
            : '教师与管理员登录'
      }}
    </h1>
    <p v-if="checking" role="status">正在读取登录状态…</p>
    <template v-else-if="user">
      <p role="status">{{ user.name }}，你已作为{{ roleName }}登录。</p>
      <p v-if="user.role === 'student'">学号：{{ user.campus_id }}</p>
      <p v-else>账号：{{ user.account }}</p>
      <section v-if="user.role === 'administrator'" aria-label="管理实验室">
        <h2>我管理的实验室</h2>
        <p v-if="labs.length === 0">
          尚未分配管理实验室，请联系项目负责人配置。
        </p>
        <ul>
          <li v-for="lab in labs" :key="lab.id">
            <button :disabled="busy" @click="openLab(lab.id)">
              {{ lab.code }} · {{ lab.name }}
            </button>
          </li>
        </ul>
        <p v-if="selectedLab" role="status">
          当前实验室：{{ selectedLab.code }} · {{ selectedLab.name }}
        </p>
      </section>
      <button :disabled="busy" @click="signOut">退出登录</button>
      <nav v-if="user.role !== 'administrator'" aria-label="功能导航">
        <button
          :aria-pressed="currentView === 'resources'"
          @click="currentView = 'resources'"
        >
          资源查询与预约
        </button>
        <button
          :aria-pressed="currentView === 'reservations'"
          @click="currentView = 'reservations'"
        >
          我的预约
        </button>
      </nav>
      <ResourceCatalog
        v-if="currentView === 'resources'"
        :can-book-equipment="user.role !== 'administrator'"
      />
      <MyReservationsView v-else />
    </template>
    <template v-else>
      <nav aria-label="登录入口">
        <button
          :disabled="busy"
          :aria-pressed="mode === 'student'"
          @click="switchMode('student')"
        >
          学生
        </button>
        <button
          :disabled="busy"
          :aria-pressed="mode === 'local'"
          @click="switchMode('local')"
        >
          教师与管理员
        </button>
      </nav>
      <form class="login-form" @submit.prevent="submit">
        <fieldset :disabled="busy">
          <template v-if="stage === 'password'">
            <p>
              {{
                mode === 'student'
                  ? '使用校园账号和密码登录。'
                  : '使用已预建的本地账号登录，身份由账号决定。'
              }}
            </p>
            <label for="account">{{
              mode === 'student' ? '校园账号' : '本地账号'
            }}</label>
            <input
              id="account"
              v-model="account"
              autocomplete="username"
              required
            />
            <label for="password">{{
              mode === 'student' ? '校园密码' : '密码'
            }}</label>
            <input
              id="password"
              v-model="password"
              type="password"
              autocomplete="current-password"
              required
            />
          </template>
          <template v-else>
            <p role="status">
              验证码已发送至校园账号绑定的手机，请在 5 分钟内完成验证。
            </p>
            <label for="code">短信验证码</label>
            <input
              id="code"
              v-model="code"
              inputmode="numeric"
              autocomplete="one-time-code"
              required
            />
          </template>
          <button type="submit">
            {{ busy ? '正在验证…' : stage === 'sms' ? '验证并登录' : '登录' }}
          </button>
          <button
            v-if="stage === 'sms'"
            type="button"
            class="secondary"
            @click="signOut"
          >
            返回账号登录
          </button>
        </fieldset>
      </form>
    </template>
    <p v-if="errorMessage" class="login-error" role="alert">
      {{ errorMessage }}
    </p>
  </main>
</template>

<style scoped>
.login-page {
  max-width: 520px;
}
.login-page.signed-in {
  max-width: 1100px;
}
.login-form fieldset {
  border: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
input,
button {
  box-sizing: border-box;
  padding: 12px;
  border: 1px solid #94a3b8;
  border-radius: 6px;
  font: inherit;
}
button {
  margin-top: 12px;
  background: #1e40af;
  color: white;
  cursor: pointer;
}
button:disabled {
  opacity: 0.6;
  cursor: wait;
}
.secondary {
  color: #1e40af;
  background: white;
}
.login-error {
  color: #b91c1c;
  line-height: 1.6;
}
</style>
