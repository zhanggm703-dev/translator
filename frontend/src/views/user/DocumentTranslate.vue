<!-- Organization: zhanggaoming -->
<template>
  <div>
    <!-- ✅ 添加 loading 状态 -->
    <el-upload
      drag
      :auto-upload="false"
      :on-change="handleChange"
      :on-remove="handleRemove"
      :file-list="fileList"
      :accept="ACCEPTED_EXTENSIONS.join(',')"
      :before-upload="beforeUpload"
      :limit="1"
      :on-exceed="() => ElMessage.warning('只能同时上传一个文件')"
    >
      <el-icon class="el-icon--upload"><upload-filled /></el-icon>
      <div class="el-upload__text">拖拽文件到此处，或<em>点击上传</em></div>
      <template #tip>
        <div class="el-upload__tip">
          支持 {{ ACCEPTED_EXTENSIONS.join(', ') }} 格式，最大 {{ MAX_FILE_SIZE_MB }}MB
        </div>
      </template>
    </el-upload>

    <div style="margin: 20px 0;">
      <el-select v-model="targetLang" placeholder="目标语言">
        <el-option label="中文" value="Chinese" />
        <el-option label="英文" value="English" />
        <el-option label="日文" value="Japanese" />
      </el-select>

      <!-- ✅ 添加 loading 防重复点击 -->
      <el-button
        type="primary"
        :loading="uploading"
        @click="upload"
        style="margin-left: 20px;"
      >
        {{ uploading ? '上传中...' : '开始翻译' }}
      </el-button>
    </div>

    <!-- ✅ 添加上传进度条 -->
    <el-progress
      v-if="uploading"
      :percentage="uploadProgress"
      :status="uploadProgress === 100 ? 'success' : ''"
      style="margin-bottom: 20px;"
    />

    <el-table :data="tasks" style="width: 100%">
      <el-table-column prop="filename" label="文件名" />
      <el-table-column prop="status" label="状态">
        <template #default="{ row }">
          <el-tag :type="statusTag(row.status)">
            {{ statusText(row.status) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="progress" label="进度">
        <template #default="{ row }">
          <el-progress
            :percentage="row.progress || 0"
            :status="row.status === 'failed' ? 'exception' : row.status === 'done' ? 'success' : ''"
          />
          <div v-if="row.stage" style="font-size:12px;color:var(--text-muted);margin-top:2px">
            {{ {parsing:'解析中',translating:'翻译中',restoring:'恢复格式',validating:'校验中'}[row.stage] || row.stage }}
          </div>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220">
        <template #default="{ row }">
          <el-button
            v-if="row.status === 'running'"
            type="warning"
            link
            @click="pauseTask(row.id)"
          >
            暂停
          </el-button>
          <el-button
            v-if="row.status === 'paused'"
            type="primary"
            link
            @click="resumeTask(row.id)"
          >
            继续
          </el-button>
          <el-button
            v-if="row.status === 'pending' || row.status === 'paused' || row.status === 'failed' || row.status === 'queued' || row.status === 'done'"
            type="danger"
            link
            @click="deleteTask(row.id)"
          >
            删除
          </el-button>
          <el-button
            v-if="row.status === 'done'"
            type="success"
            link
            @click="download(row.id, row.name)"
          >
            下载
          </el-button>
          <el-button
            v-if="row.status === 'done'"
            type="primary"
            link
            @click="showPreview(row.id)"
          >
            预览
          </el-button>
          <el-button
            v-else-if="row.status === 'failed'"
            type="success"
            size="small"
            @click="handleRetry(row.id)"
            style="margin-right:4px"
          >
            重试
          </el-button>
          <el-button
            v-if="row.status === 'failed'"
            type="danger"
            link
            @click="showError(row)"
          >
            查看错误
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>

  <!-- 翻译预览 -->
  <TranslationPreview :task-id="previewTaskId" :visible="previewVisible" @close="previewVisible=false" />
</template>

<script>
import { ref, onMounted, onUnmounted, shallowRef } from 'vue'
import client from '@/api/client'
import { ElMessage, ElMessageBox } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import TranslationPreview from '@/components/TranslationPreview.vue'

export default {
  name: 'DocumentTranslate',
  components: { UploadFilled, TranslationPreview },

  setup() {
    // =========================
    // 常量
    // =========================
    const ACCEPTED_EXTENSIONS = ['.docx', '.pptx', '.xlsx', '.xlsm', '.txt']
    const MAX_FILE_SIZE_MB = 50
    const MAX_FILE_SIZE = MAX_FILE_SIZE_MB * 1024 * 1024
    const CHUNK_SIZE = 5 * 1024 * 1024
    const WS_RECONNECT_DELAY = 3000
    const WS_MAX_RECONNECT = 5
    const POLL_INTERVAL = 3000
    const TASK_REFRESH_INTERVAL = 30000 // 30秒刷新一次任务列表

    // =========================
    // 状态
    // =========================
    const fileList = ref([])
    const targetLang = ref('Chinese')
    const sourceLang = ref('auto')
    const tasks = ref([])
    const uploading = ref(false)
    const uploadProgress = ref(0)
    const previewVisible = ref(false)
    const previewTaskId = ref('')

    // ✅ 用 shallowRef 存储 WebSocket，避免深度代理
    const wsMap = shallowRef({})
    const wsReconnectCount = {}
    const pollIntervals = {}
    let taskRefreshTimer = null

    // =========================
    // 工具函数
    // =========================
    const generateUUID = () =>
      'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0
        return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
      })

    const getExt = (filename) => {
      const idx = filename.lastIndexOf('.')
      return idx >= 0 ? filename.substring(idx).toLowerCase() : ''
    }

    // =========================
    // 文件校验
    // =========================
    const beforeUpload = (file) => {
      const ext = getExt(file.name)
      if (!ACCEPTED_EXTENSIONS.includes(ext)) {
        ElMessage.error(`不支持 ${ext} 格式，仅支持 ${ACCEPTED_EXTENSIONS.join(', ')}`)
        return false
      }
      if (file.size > MAX_FILE_SIZE) {
        ElMessage.error(`文件大小不能超过 ${MAX_FILE_SIZE_MB}MB`)
        return false
      }
      return true
    }

    const handleChange = (file, files) => {
      // ✅ 拖拽时也校验类型和大小
      if (file.raw && !beforeUpload(file.raw)) {
        fileList.value = files.filter((f) => f.uid !== file.uid)
        return
      }
      fileList.value = files
    }

    const handleRemove = () => {
      fileList.value = []
    }

    // =========================
    // 分片上传（带重试）
    // =========================
    const uploadChunkWithRetry = async (formData, params, maxRetries = 3) => {
      for (let attempt = 1; attempt <= maxRetries; attempt++) {
        try {
          await client.post('/api/upload_chunk', formData, {
            params,
            timeout: 60000, // 单个分片60秒超时
          })
          return
        } catch (err) {
          if (attempt === maxRetries) throw err
          // 等待后重试（指数退避）
          await new Promise((r) => setTimeout(r, 1000 * attempt))
        }
      }
    }

    const uploadFileInChunks = async (file) => {
      const totalChunks = Math.ceil(file.size / CHUNK_SIZE)
      const fileId = generateUUID()
      let uploadedChunks = 0

      // ✅ 顺序上传（后端防重复写入，但确保顺序可靠）
      for (let i = 0; i < totalChunks; i++) {
        const chunk = file.slice(i * CHUNK_SIZE, (i + 1) * CHUNK_SIZE)
        const formData = new FormData()
        formData.append('file', chunk)

        const params = {
          task_id: fileId,
          chunk_index: i,
          total_chunks: totalChunks,
          filename: file.name,
          target_lang: targetLang.value,
          source_lang: sourceLang.value,
        }

        await uploadChunkWithRetry(formData, params)

        uploadedChunks++
        uploadProgress.value = Math.round((uploadedChunks / totalChunks) * 100)
      }

      const ext = getExt(file.name)
      return `uploads/${fileId}${ext}`
    }

    // =========================
    // 上传入口
    // =========================
    const upload = async () => {
      if (!fileList.value.length) return ElMessage.warning('请选择文件')
      if (uploading.value) return

      const file = fileList.value[0].raw

      // ✅ 前端校验
      if (!beforeUpload(file)) return

      uploading.value = true
      uploadProgress.value = 0

      try {
        const fileId = await uploadFileInChunks(file)

        ElMessage.success('任务已创建')
        uploadProgress.value = 100

        await fetchTasks()
      } catch (err) {
        console.error(err)
        const detail = err.response?.data?.detail || '上传失败'
        // 429 并发限制 → 用 warning 提示，其他错误用 error
        if (err.response?.status === 429) {
          ElMessage.warning(detail)
        } else {
          ElMessage.error(detail)
        }
      } finally {
        uploading.value = false
      }
    }

    // =========================
    // 任务列表
    // =========================
    const fetchTasks = async () => {
      try {
        const res = await client.get('/api/tasks', { timeout: 10000, params: { type: 'document' } })
        tasks.value = res.data.items || res.data
      } catch (err) {
        console.error('获取任务列表失败', err)
      }
    }

    // ✅ 定时刷新任务列表
    const startTaskRefresh = () => {
      if (taskRefreshTimer) return
      taskRefreshTimer = setInterval(fetchTasks, TASK_REFRESH_INTERVAL)
    }

    const stopTaskRefresh = () => {
      if (taskRefreshTimer) {
        clearInterval(taskRefreshTimer)
        taskRefreshTimer = null
      }
    }

    // =========================
    // WebSocket 管理
    // =========================
    const connectWebSocket = (taskId) => {
      // 关闭已有连接
      if (wsMap.value[taskId]) {
        wsMap.value[taskId].close()
      }

      // ✅ 重置重连计数
      wsReconnectCount[taskId] = 0

      createWebSocket(taskId)
    }

    const createWebSocket = async (taskId) => {
      // P1-1: 先获取一次性短期票据，再连接（不在 URL 使用长期 JWT）
      let ticket = ''
      try {
        const r = await client.post(`/api/tasks/${taskId}/ws-ticket`)
        ticket = r.data.ticket
      } catch (e) {
        console.warn(`获取 ws 票据失败，切换轮询: ${taskId}`)
        startFallbackPolling(taskId)
        return
      }
      const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${protocol}://${window.location.host}/ws/${taskId}?ticket=${encodeURIComponent(ticket)}`)

      ws.onopen = () => {
        wsReconnectCount[taskId] = 0 // 连接成功重置计数
      }

      ws.onmessage = (event) => {
        const data = JSON.parse(event.data)
        updateTaskState(taskId, data)

        // ✅ 任务完成或失败时关闭 WebSocket
        if (data.status === 'done' || data.status === 'failed') {
          closeWebSocket(taskId)
        }
      }

      ws.onerror = (err) => {
        console.error(`WebSocket error [${taskId}]`, err)
      }

      ws.onclose = (event) => {
        const currentWs = wsMap.value[taskId]
        // ✅ 只清理是当前 ws 的引用
        if (currentWs === ws) {
          delete wsMap.value[taskId]
        }

        // ✅ 只有非正常关闭且任务未完成时才重连
        const task = tasks.value.find((t) => t.id === taskId)
        const isTaskDone = task && (task.status === 'done' || task.status === 'failed')

        if (!isTaskDone && !event.wasClean) {
          const count = wsReconnectCount[taskId] || 0
          if (count < WS_MAX_RECONNECT) {
            wsReconnectCount[taskId] = count + 1
            console.log(`WebSocket 重连 ${taskId} (${count + 1}/${WS_MAX_RECONNECT})`)
            setTimeout(() => createWebSocket(taskId), WS_RECONNECT_DELAY)
          } else {
            console.warn(`WebSocket 重连次数耗尽，切换轮询: ${taskId}`)
            startFallbackPolling(taskId)
          }
        }
      }

      // ✅ 使用新的 Map 引用触发响应式更新
      wsMap.value = { ...wsMap.value, [taskId]: ws }
    }

    const closeWebSocket = (taskId) => {
      const ws = wsMap.value[taskId]
      if (ws) {
        // 标记为正常关闭，不触发重连
        ws.onclose = null
        ws.close()
        const newMap = { ...wsMap.value }
        delete newMap[taskId]
        wsMap.value = newMap
      }
      // 同时清理轮询
      stopFallbackPolling(taskId)
    }

    // ✅ 统一更新任务状态
    const updateTaskState = (taskId, data) => {
      const task = tasks.value.find((t) => t.id === taskId)
      if (!task) return

      if (data.progress !== undefined) task.progress = data.progress
      if (data.status) task.status = data.status
      if (data.result) task.result_path = data.result
      if (data.error) task.error = data.error
      if (data.stage) task.stage = data.stage
    }

    // =========================
    // Fallback 轮询
    // =========================
    const startFallbackPolling = (taskId) => {
      // 防止重复创建
      stopFallbackPolling(taskId)

      let consecutiveFailures = 0
      const maxFailures = 3

      const interval = setInterval(async () => {
        try {
          const res = await client.get(`/api/tasks/${taskId}`, { timeout: 10000 })
          consecutiveFailures = 0  // 成功后重置
          updateTaskState(taskId, {
            status: res.data.status,
            progress: res.data.progress,
            result: res.data.result,
            error: res.data.error,
          })

          if (res.data.status === 'done' || res.data.status === 'failed') {
            stopFallbackPolling(taskId)
          }
        } catch (e) {
          consecutiveFailures++
          console.error(`轮询失败 [${taskId}] (${consecutiveFailures}/${maxFailures})`, e)
          if (consecutiveFailures >= maxFailures) {
            stopFallbackPolling(taskId)
          }
        }
      }, POLL_INTERVAL)

      pollIntervals[taskId] = interval
    }

    const stopFallbackPolling = (taskId) => {
      if (pollIntervals[taskId]) {
        clearInterval(pollIntervals[taskId])
        delete pollIntervals[taskId]
      }
    }

    // =========================
    // 下载 & 错误展示
    // =========================
    const download = async (taskId, name) => {
      try {
        const res = await client.get(`/api/translate/download/${taskId}`, { responseType: 'blob', timeout: 600000 })
        const blob = new Blob([res.data])
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `translated_${name || taskId}`
        document.body.appendChild(a)
        a.click()
        a.remove()
        URL.revokeObjectURL(url)
      } catch (e) {
        ElMessage.error('下载失败')
      }
    }

    const showError = (row) => {
      ElMessageBox.alert(row.error || '未知错误', '错误详情', {
        type: 'error',
        confirmButtonText: '确定',
      })
    }

    // =========================
    // 状态显示
    // =========================
    const statusTag = (status) =>
      ({ queued: 'info', running: 'warning', paused: 'warning', done: 'success', failed: 'danger' }[status] || 'info')

    const statusText = (status) =>
      ({ queued: '排队中', running: '翻译中', paused: '已暂停', done: '已完成', failed: '失败' }[status] || status)

    // =========================
    // 暂停 / 继续
    // =========================
    const pauseTask = async (taskId) => {
      try {
        await client.post(`/api/tasks/${taskId}/pause`)
        ElMessage.success('任务已暂停')
        fetchTasks()
      } catch (err) {
        ElMessage.error(err.response?.data?.detail || '暂停失败')
      }
    }

    const resumeTask = async (taskId) => {
      try {
        await client.post(`/api/tasks/${taskId}/resume`)
        ElMessage.success('任务已继续')
        fetchTasks()
      } catch (err) {
        ElMessage.error(err.response?.data?.detail || '继续失败')
      }
    }

    const deleteTask = async (taskId) => {
      try {
        await ElMessageBox.confirm('确定要删除这个任务吗？', '确认删除', {
          confirmButtonText: '删除',
          cancelButtonText: '取消',
          type: 'warning',
        })
      } catch {
        return
      }
      try {
        await client.delete(`/api/tasks/${taskId}`)
        ElMessage.success('任务已删除')
        fetchTasks()
      } catch (err) {
        ElMessage.error(err.response?.data?.detail || '删除失败')
      }
    }

    const handleRetry = async (taskId) => {
      try {
        await client.post(`/api/tasks/${taskId}/retry`)
        ElMessage.success('已重新提交翻译')
        fetchTasks()
      } catch (err) {
        ElMessage.error(err.response?.data?.detail || '重试失败')
      }
    }

    // =========================
    // 生命周期
    // =========================
    onMounted(async () => {
      await fetchTasks()
      // 恢复进行中的任务 WebSocket 连接（支持页面刷新/重开）
      tasks.value.forEach(t => {
        if (t.status === 'running' || t.status === 'queued') {
          connectWebSocket(t.id)
        }
      })
      startTaskRefresh()
    })

    onUnmounted(() => {
      // ✅ 清理所有 WebSocket
      Object.entries(wsMap.value).forEach(([taskId, ws]) => {
        if (ws) {
          ws.onclose = null // 防止触发重连
          ws.close()
        }
      })
      wsMap.value = {}

      // ✅ 清理所有轮询
      Object.keys(pollIntervals).forEach(stopFallbackPolling)

      // ✅ 清理任务列表刷新定时器
      stopTaskRefresh()
    })

    return {
      fileList,
      targetLang,
      tasks,
      uploading,
      uploadProgress,
      ACCEPTED_EXTENSIONS,
      MAX_FILE_SIZE_MB,
      handleChange,
      handleRemove,
      beforeUpload,
      upload,
      download,
      showError,
      pauseTask,
      resumeTask,
      deleteTask,
      handleRetry,
      previewVisible, previewTaskId,
      showPreview(taskId) { previewTaskId.value = taskId; previewVisible.value = true },
      statusTag,
      statusText,
      ElMessage,
    }
  },
}
</script>

<style scoped>
.el-upload__text em {
  color: #409eff;
}
.el-upload__tip {
  color: #909399;
  font-size: 12px;
  margin-top: 4px;
}
</style>
