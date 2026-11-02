<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElButton } from 'element-plus'
import 'element-plus/es/components/button/style/css'
import { getHealth } from '../api/health'

const loading = ref(false)
const message = ref('正在检查服务连接…')
const connected = ref(false)

async function checkConnection() {
  loading.value = true

  try {
    const health = await getHealth()
    connected.value = health.status === 'ok'
    message.value = connected.value ? '服务连接正常' : '服务暂不可用'
  } catch {
    connected.value = false
    message.value = '暂时无法连接服务，请稍后重试。'
  } finally {
    loading.value = false
  }
}

onMounted(checkConnection)
</script>

<template>
  <main>
    <p class="eyebrow">实验室共享设备</p>
    <h1>实验室设备预约</h1>
    <p class="intro">查询各实验室的设备与可用时段，安排你的实验时间。</p>
    <p role="status" :class="{ connected }">{{ message }}</p>
    <ElButton :loading="loading" @click="checkConnection"
      >重新检查连接</ElButton
    >
  </main>
</template>
