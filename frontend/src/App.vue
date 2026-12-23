<!-- Organization: zhanggaoming -->
<template>
  <router-view />
</template>

<script setup>
import { onMounted, onUnmounted } from 'vue'
import client from '@/api/client'
import { ElNotification } from 'element-plus'

// ── 健康检查轮询 ──
const SERVICE_LABELS = {
  api: 'API 服务',
  database: '数据库',
  minio: 'MinIO 对象存储',
  engine: '翻译引擎',
}

const prevState = {}
let timer = null

const getRole = () => {
  try { return JSON.parse(sessionStorage.getItem('user') || '{}').role } catch { return null }
}

const checkHealth = async () => {
  try {
    const r = await client.get('/api/health', { timeout: 5000 })
    const s = r.data
    const isAdmin = getRole() === 'admin'

    for (const [key, label] of Object.entries(SERVICE_LABELS)) {
      if (key === 'engine') {
        const engStatus = s.engine_status || 'unknown'
        if (engStatus !== 'ok' && prevState['engine_status'] === 'ok') {
          ElNotification({
            title: isAdmin ? '翻译引擎异常' : '系统异常',
            message: isAdmin
              ? `${s.engine || '引擎'} 不可用: ${engStatus.substring(0, 80)}`
              : '翻译服务暂不可用，请联系管理员',
            type: isAdmin ? 'error' : 'warning',
            duration: 10000,
          })
        } else if (engStatus === 'ok' && prevState['engine_status'] === 'error') {
          ElNotification({ title: '翻译引擎已恢复', message: '翻译服务已恢复正常', type: 'success', duration: 5000 })
        }
        prevState['engine_status'] = engStatus
        continue
      }

      const status = s[key] || 'unknown'
      if (status !== 'ok' && prevState[key] === 'ok') {
        ElNotification({
          title: isAdmin ? `${label} 异常` : '系统异常',
          message: isAdmin
            ? `${label} 状态: ${status.substring(0, 100)}`
            : '系统部分功能暂不可用，请联系管理员',
          type: isAdmin ? 'error' : 'warning',
          duration: isAdmin ? 10000 : 6000,
        })
      } else if (status === 'ok' && prevState[key] === 'error') {
        ElNotification({ title: `${label} 已恢复`, message: `${label} 已恢复正常`, type: 'success', duration: 5000 })
      }
      prevState[key] = status
    }
  } catch {
    // 后端不可达时不弹窗（用户已经看到 502/连接失败）
  }
}

onMounted(() => {
  checkHealth()
  timer = setInterval(checkHealth, 30000)
})

onUnmounted(() => {
  clearInterval(timer)
})
</script>

<style>
/* 全局样式已在 global.css 中 */
</style>
