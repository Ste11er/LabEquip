<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  currentStudent,
  loginStudent,
  logout,
  verifyStudent,
} from '../api/auth'
import type { Student } from '../types/auth'

const student = ref<Student | null>(null)
const account = ref('')
const password = ref('')
const code = ref('')
const stage = ref<'password' | 'sms'>('password')
const busy = ref(false)
const checking = ref(true)
const errorMessage = ref('')

function showError(error: unknown) {
  errorMessage.value =
    error instanceof Error ? error.message : '操作失败，请稍后重试。'
}

async function submit() {
  if (busy.value) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result =
      stage.value === 'sms'
        ? await verifyStudent(code.value.trim())
        : await loginStudent(account.value.trim(), password.value)
    if (result.status === 'mfa_required') {
      stage.value = 'sms'
    } else {
      student.value = result.user
      stage.value = 'password'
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
    student.value = null
    stage.value = 'password'
    code.value = ''
    password.value = ''
  } catch (error) {
    showError(error)
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  try {
    student.value = await currentStudent()
  } catch (error) {
    showError(error)
  } finally {
    checking.value = false
  }
})
</script>

<template>
  <main class="login-page">
    <p class="eyebrow">实验室与设备管理系统</p>
    <h1>学生登录</h1>
    <p v-if="checking" role="status">正在读取登录状态…</p>
    <template v-else-if="student">
      <p role="status">{{ student.name }}，你已登录。</p>
      <p>学号：{{ student.campus_id }}</p>
      <button :disabled="busy" @click="signOut">退出登录</button>
    </template>
    <form v-else class="login-form" @submit.prevent="submit">
      <fieldset :disabled="busy">
        <template v-if="stage === 'password'">
          <p>使用校园账号和密码登录。</p>
          <label for="account">校园账号</label>
          <input
            id="account"
            v-model="account"
            autocomplete="username"
            required
          />
          <label for="password">校园密码</label>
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
    <p v-if="errorMessage" class="login-error" role="alert">
      {{ errorMessage }}
    </p>
  </main>
</template>

<style scoped>
.login-page {
  max-width: 520px;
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
