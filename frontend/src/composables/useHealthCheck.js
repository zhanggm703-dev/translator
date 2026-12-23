// Organization: zhanggaoming
import { ref, onMounted, onUnmounted } from 'vue'
import { ElNotification } from 'element-plus'
import client from '@/api/client'

/**
 * 健康检查轮询 composable
 * 每 30 秒检查一次，服务状态变化时弹窗告警
 *
 * @param {import('vue').Ref<object>} userRef - 当前用户 ref（含 role 字段）
 */
export function useHealthCheck(userRef) {
  const healthy = ref(true)
  const prevState = ref({})
  let timer = null

  const SERVICE_LABELS = {
    api: 'API 服务',
    database: '数据库',
    minio: 'MinIO 对象存储',
    engine: '翻译引擎',
  }

  const check = async () => {
    try {
      const r = await client.get('/api/health', { timeout: 5000 })
      const s = r.data
      const isAdmin = userRef?.value?.role === 'admin'

      // 检查每个服务
      for (const [key, label] of Object.entries(SERVICE_LABELS)) {
        const current = s[key] || 'unknown'
        const statusOk = current === 'ok'

        // engine_status 单独处理（engine 字段总是 "ollama"/"vllm"）
        if (key === 'engine') {
          const engStatus = s.engine_status || 'unknown'
          if (engStatus !== 'ok' && prevState.value['engine_status'] !== 'error') {
            if (isAdmin) {
              ElNotification({
                title: '翻译引擎异常',
                message: `引擎 ${s.engine} 不可用: ${engStatus.substring(0, 80)}`,
                type: 'error',
                duration: 10000,
              })
            } else {
              ElNotification({
                title: '系统异常',
                message: '翻译服务暂不可用，请联系管理员',
                type: 'warning',
                duration: 6000,
              })
            }
          } else if (engStatus === 'ok' && prevState.value['engine_status'] === 'error') {
            ElNotification({
              title: '翻译引擎已恢复',
              message: `引擎 ${s.engine} 已恢复正常`,
              type: 'success',
              duration: 5000,
            })
          }
          prevState.value['engine_status'] = engStatus
          continue
        }

        if (!statusOk && prevState.value[key] !== 'error') {
          if (isAdmin) {
            ElNotification({
              title: `${label} 异常`,
              message: `${label} 状态: ${current.substring(0, 100)}`,
              type: 'error',
              duration: 10000,
            })
          } else {
            ElNotification({
              title: '系统异常',
              message: '系统部分功能暂不可用，请联系管理员',
              type: 'warning',
              duration: 6000,
            })
          }
        } else if (statusOk && prevState.value[key] === 'error') {
          ElNotification({
            title: `${label} 已恢复`,
            message: `${label} 已恢复正常`,
            type: 'success',
            duration: 5000,
          })
        }

        prevState.value[key] = statusOk ? 'ok' : 'error'
      }

      healthy.value = true
    } catch {
      // 后端完全不可达时不弹窗（浏览器已经 502/连接失败）
      healthy.value = false
    }
  }

  onMounted(() => {
    check()
    timer = setInterval(check, 30000)
  })

  onUnmounted(() => {
    clearInterval(timer)
  })

  return { healthy, check }
}
