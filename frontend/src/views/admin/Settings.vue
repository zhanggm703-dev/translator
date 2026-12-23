<!-- Organization: zhanggaoming -->
<template>
  <div class="settings-page">
    <!-- ==================== 并发控制 ==================== -->
    <el-card style="margin-bottom:16px">
      <template #header>
        <div class="card-header">文档翻译并发控制</div>
      </template>

      <el-alert type="info" :closable="false" show-icon style="margin-bottom:20px">
        <template #title>
          设置同时进行文档翻译的最大任务数。超过限制后，新的文档翻译请求会被提示等待。
        </template>
      </el-alert>

      <el-form :inline="true" style="align-items:center">
        <el-form-item label="最大并发数">
          <el-input-number v-model="limit" :min="1" :max="10" :step="1" size="large" style="width:180px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="saveLimit" size="large">保存设置</el-button>
        </el-form-item>
      </el-form>

      <el-divider />

      <el-descriptions title="当前状态" :column="2" border>
        <el-descriptions-item label="并发上限">
          <el-tag type="primary" size="large">{{ currentLimit }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="当前活跃任务">
          <el-tag :type="activeCount >= currentLimit ? 'danger' : 'success'" size="large">{{ activeCount }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="使用率">
          <el-progress
            :percentage="usagePercent"
            :status="usagePercent >= 100 ? 'exception' : usagePercent >= 80 ? 'warning' : ''"
            :stroke-width="16"
          />
        </el-descriptions-item>
        <el-descriptions-item label="队列状态">
          <el-tag v-if="activeCount >= currentLimit" type="danger">已满</el-tag>
          <el-tag v-else type="success">可用 ({{ currentLimit - activeCount }} 个空位)</el-tag>
        </el-descriptions-item>
      </el-descriptions>

      <!-- 进行中的文档翻译任务 -->
      <div class="task-section">
        <div class="task-section-header">
          <span class="task-section-title">进行中的文档翻译任务</span>
          <el-button size="small" @click="loadTasks" :loading="taskLoading">刷新</el-button>
        </div>
        <el-table
          :data="activeTasks"
          v-loading="taskLoading"
          stripe
          size="small"
          empty-text="当前没有进行中的文档翻译任务"
        >
          <el-table-column prop="username" label="用户" width="150" />
          <el-table-column prop="filename" label="文件" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">{{ row.filename || '-' }}</template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="taskStatusType(row.status)" size="small">{{ taskStatusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="进度" width="150">
            <template #default="{ row }">
              <el-progress :percentage="Math.round(row.progress || 0)" :stroke-width="10" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110" fixed="right">
            <template #default="{ row }">
              <el-button
                type="danger"
                size="small"
                :loading="deletingId === row.task_id"
                @click="handleForceDelete(row)"
              >强制删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </el-card>

    <!-- ==================== 模型切换 ==================== -->
    <el-card style="margin-bottom:16px">
      <template #header>
        <div class="card-header">
          <span>模型切换</span>
          <div class="header-right-info">
            <span v-if="gpuInfo.available" class="gpu-badge">
              GPU: {{ gpuInfo.gpus?.[0]?.name || 'NVIDIA' }}
              ({{ gpuInfo.gpus?.[0]?.mem_total_mb ? (gpuInfo.gpus[0].mem_total_mb / 1024).toFixed(1) + 'GB' : '?' }}
              {{ gpuInfo.gpu_count > 1 ? '×' + gpuInfo.gpu_count : '' }})
            </span>
            <el-tag v-else type="warning" size="small">无GPU</el-tag>
          </div>
        </div>
      </template>

      <!-- 当前配置 -->
      <el-alert :type="engineSynced ? 'success' : 'warning'" :closable="false" style="margin-bottom:16px">
        <template #title>
          <span>运行时: <strong>{{ currentEngine.toUpperCase() }}</strong> / <strong>{{ activeModel }}</strong></span>
          <span v-if="!engineSynced" style="margin-left:8px">
            <el-tag type="warning" size="small">待同步</el-tag>
          </span>
          <span v-if="fileEngine" style="margin-left:8px; font-size:12px; color:#909399">
            配置文件: {{ fileEngine }} / {{ fileModel }}
          </span>
        </template>
      </el-alert>

      <el-form label-width="100px">
        <!-- 引擎选择 -->
        <el-form-item label="翻译引擎">
          <el-radio-group v-model="engineForm.engine" @change="onEngineChange">
            <el-radio-button value="ollama">Ollama</el-radio-button>
            <el-radio-button value="vllm">vLLM (GPU)</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <!-- 模型选择 -->
        <el-form-item label="模型">
          <el-select
            v-model="engineForm.model"
            placeholder="选择模型"
            style="width:420px"
            filterable
            :loading="loadingModels"
            @change="onModelChange"
          >
            <el-option
              v-for="m in availableModels"
              :key="m"
              :label="m"
              :value="m"
            >
              <span>{{ m }}</span>
              <el-tag v-if="isModelLoaded(m)" size="small" type="success" style="margin-left:8px">已加载</el-tag>
            </el-option>
          </el-select>
          <el-button
            v-if="engineForm.model && !isModelLoaded(engineForm.model)"
            type="warning"
            plain
            size="small"
            style="margin-left:8px"
            @click="showDownloadDialog"
          >
            下载模型
          </el-button>
        </el-form-item>

        <!-- 兼容性提示 -->
        <el-form-item v-if="compatResult !== null">
          <el-alert
            :type="compatResult.compatible ? 'success' : 'error'"
            :closable="false"
            show-icon
          >
            <template #title>{{ compatResult.reason }}</template>
          </el-alert>
        </el-form-item>

        <!-- 操作按钮 -->
        <el-form-item>
          <el-button type="primary" :loading="applying" @click="applyConfig" :disabled="!engineForm.model">
            {{ applying ? '应用中...' : '应用配置' }}
          </el-button>
          <el-button @click="resetForm">重置</el-button>
        </el-form-item>
      </el-form>

      <!-- 切换结果消息 -->
      <div v-if="applyMsg" :class="['apply-msg', applyMsgType]">{{ applyMsg }}</div>
    </el-card>

    <!-- ==================== 模型下载对话框 ==================== -->
    <el-dialog
      v-model="downloadVisible"
      title="模型下载"
      width="520px"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
    >
      <div style="text-align:center; padding:20px 0">
        <p style="margin-bottom:16px; font-size:15px">
          正在下载 <strong>{{ downloadModel }}</strong>
        </p>

        <template v-if="downloadStatus === 'pulling'">
          <el-progress
            :percentage="downloadProgress"
            :status="downloadProgress === 100 ? 'success' : ''"
            :stroke-width="20"
            style="margin-bottom:12px"
          />
          <p style="color:#909399; font-size:13px">{{ downloadMessage }}</p>
        </template>

        <template v-else-if="downloadStatus === 'done'">
          <el-result icon="success" title="下载完成" :sub-title="downloadMessage">
            <template #extra>
              <el-button type="primary" @click="onDownloadDone">确定</el-button>
            </template>
          </el-result>
        </template>

        <template v-else-if="downloadStatus === 'failed'">
          <el-result icon="error" title="下载失败" :sub-title="downloadMessage">
            <template #extra>
              <el-button @click="downloadVisible = false">关闭</el-button>
              <el-button type="primary" @click="retryDownload">重试</el-button>
            </template>
          </el-result>
        </template>

        <template v-else>
          <p style="color:#909399">{{ downloadMessage }}</p>
        </template>
      </div>

      <template #footer v-if="downloadStatus === 'pulling'">
        <el-button @click="downloadVisible = false" :disabled="downloadStatus === 'pulling'">后台运行</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getConcurrency, updateConcurrency,
  getModels, getEngineConfig, updateEngineConfig,
  pullModel, getPullProgress, verifyModel,
  getActiveDocTasks, forceDeleteDocTask
} from '@/api/admin'

// ── 并发控制 ──
const limit = ref(4)
const currentLimit = ref(4)
const activeCount = ref(0)
const saving = ref(false)

const usagePercent = computed(() => {
  if (currentLimit.value === 0) return 0
  return Math.round((activeCount.value / currentLimit.value) * 100)
})

const loadConcurrency = async () => {
  try {
    const res = await getConcurrency()
    limit.value = res.data.limit
    currentLimit.value = res.data.limit
    activeCount.value = res.data.active_count
  } catch (err) {
    ElMessage.error('加载并发配置失败')
  }
}

const saveLimit = async () => {
  if (saving.value) return
  if (!limit.value || limit.value < 1 || limit.value > 10) {
    ElMessage.warning('并发数需在 1-10 之间')
    return
  }
  saving.value = true
  try {
    const res = await updateConcurrency({ limit: limit.value })
    currentLimit.value = res.data.limit
    ElMessage.success(res.data.message || '已更新')
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

// ── 进行中的文档翻译任务（可在设置页强制删除）──
const activeTasks = ref([])
const taskLoading = ref(false)
const deletingId = ref('')
const taskStatusType = (s) => ({ pending: 'info', queued: 'warning', running: 'primary', paused: 'warning' }[s] || 'info')
const taskStatusLabel = (s) => ({ pending: '排队中', queued: '重试排队', running: '翻译中', paused: '已暂停' }[s] || s)

const loadTasks = async () => {
  taskLoading.value = true
  try {
    const res = await getActiveDocTasks()
    activeTasks.value = res.data.items || []
    if (res.data.active_count !== undefined) activeCount.value = res.data.active_count
  } catch (err) {
    // 定时刷新时静默失败，不打扰用户
  } finally {
    taskLoading.value = false
  }
}

const handleForceDelete = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确定要强制删除用户「${row.username}」的任务「${row.filename || row.task_id}」吗？该任务会立即中断。`,
      '强制删除任务',
      { type: 'warning', confirmButtonText: '强制删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  deletingId.value = row.task_id
  try {
    const res = await forceDeleteDocTask(row.task_id)
    ElMessage.success(res.data.message || '任务已强制删除')
    await loadTasks()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '删除失败')
  } finally {
    deletingId.value = ''
  }
}

// ── 模型管理 ──
const engineForm = ref({ engine: 'ollama', model: '' })
const currentEngine = ref('ollama')
const currentOllamaModel = ref('')
const currentVllmModel = ref('')
const availableModels = ref([])
const loadedModels = ref([])
const gpuInfo = ref({ available: false, gpus: [], gpu_count: 0 })
const loadingModels = ref(false)
const applying = ref(false)
const applyMsg = ref('')
const applyMsgType = ref('success')
const compatResult = ref(null)
const activeModel = ref('')
const engineSynced = ref(true)
const fileEngine = ref('')
const fileModel = ref('')

// ── 下载对话框 ──
const downloadVisible = ref(false)
const downloadModel = ref('')
const downloadStatus = ref('')   // '' | 'pulling' | 'done' | 'failed'
const downloadProgress = ref(0)
const downloadMessage = ref('')
let downloadTimer = null
let downloadTaskId = ''

const isModelLoaded = (model) => loadedModels.value.includes(model)

const loadModels = async () => {
  loadingModels.value = true
  try {
    // 并行加载模型列表 + 引擎状态
    const [modelsRes, engineRes] = await Promise.all([
      getModels(),
      getEngineConfig()
    ])
    const d = modelsRes.data
    const ed = engineRes.data

    currentEngine.value = d.current_engine
    currentOllamaModel.value = d.current_ollama_model
    currentVllmModel.value = d.current_vllm_model
    activeModel.value = ed.active_model || (d.current_engine === 'ollama' ? d.current_ollama_model : d.current_vllm_model)
    engineSynced.value = ed.synced !== false
    fileEngine.value = ed.file_config?.TRANSLATE_ENGINE || ''
    fileModel.value = (ed.file_config?.TRANSLATE_ENGINE === 'ollama' ? ed.file_config?.MODEL : ed.file_config?.VLLM_MODEL) || ''
    gpuInfo.value = d.gpu || { available: false, gpus: [], gpu_count: 0 }

    // 当前已加载的模型
    if (d.current_engine === 'ollama') {
      loadedModels.value = d.ollama_models || []
    } else {
      loadedModels.value = d.vllm_models || []
    }
    // 可用模型（已加载 + 预设）
    if (d.ollama_available) {
      availableModels.value = [...new Set([...d.ollama_models, 'qwen2.5:14b', 'qwen2.5:7b', 'qwen2.5:32b'])]
    } else {
      availableModels.value = ['translategemma:27b', 'qwen2.5:14b', 'qwen2.5:7b', 'qwen2.5:32b', 'llama3.1:8b']
    }

    // 初始化表单
    engineForm.value.engine = d.current_engine
    engineForm.value.model = d.current_engine === 'ollama' ? d.current_ollama_model : d.current_vllm_model

    // 重置兼容性检查
    compatResult.value = null

    if (d.current_engine === 'vllm') {
      onEngineChange('vllm')
    }
  } catch (e) {
    ElMessage.error('加载模型列表失败')
  } finally {
    loadingModels.value = false
  }
}

const onEngineChange = (val) => {
  engineForm.value.engine = val
  engineForm.value.model = val === 'ollama' ? currentOllamaModel.value : currentVllmModel.value
  compatResult.value = null

  // 切换可用模型列表
  if (val === 'vllm') {
    availableModels.value = [
      'Qwen/Qwen2.5-7B-Instruct',
      'Qwen/Qwen2.5-14B-Instruct',
      'Qwen/Qwen2.5-14B-Instruct-AWQ',
      'Qwen/Qwen2.5-14B-Instruct-GPTQ-Int8',
      'Qwen/Qwen2.5-32B-Instruct-AWQ',
      'Qwen/Qwen2.5-72B-Instruct-AWQ',
    ]
  } else {
    loadModels() // 重新从服务器加载 Ollama 模型列表
  }
}

const onModelChange = async (model) => {
  if (!model) return
  // 自动校验兼容性
  if (engineForm.value.engine === 'vllm') {
    try {
      const r = await verifyModel({ engine: 'vllm', model })
      compatResult.value = r.data
    } catch (e) {
      compatResult.value = null
    }
  } else {
    compatResult.value = null
  }
}

const applyConfig = async () => {
  if (!engineForm.value.model) {
    ElMessage.warning('请选择模型')
    return
  }

  // vLLM 先检查兼容性
  if (engineForm.value.engine === 'vllm' && compatResult.value && !compatResult.value.compatible) {
    ElMessageBox.confirm(
      compatResult.value.reason + '\n\n是否仍然应用该配置？（切换后可能无法正常工作）',
      '兼容性警告',
      { confirmButtonText: '仍然应用', cancelButtonText: '取消', type: 'warning' }
    ).then(() => doApply()).catch(() => {})
    return
  }

  // 检查模型是否已下载
  if (!isModelLoaded(engineForm.value.model)) {
    ElMessageBox.confirm(
      `模型 "${engineForm.value.model}" 尚未下载。\n是否先下载模型？`,
      '模型未就绪',
      { confirmButtonText: '下载', cancelButtonText: '仅切换配置', type: 'warning' }
    ).then(() => {
      showDownloadDialog()
    }).catch(() => {
      doApply()
    })
    return
  }

  doApply()
}

const doApply = async () => {
  applying.value = true
  applyMsg.value = ''
  try {
    const body = { engine: engineForm.value.engine }
    if (engineForm.value.engine === 'ollama') {
      body.ollama_model = engineForm.value.model
    } else {
      body.vllm_model = engineForm.value.model
    }
    const r = await updateEngineConfig(body)
    applyMsg.value = r.data.message || '配置已应用'
    applyMsgType.value = 'success'
    currentEngine.value = engineForm.value.engine
    activeModel.value = engineForm.value.model
    if (engineForm.value.engine === 'ollama') {
      currentOllamaModel.value = engineForm.value.model
    } else {
      currentVllmModel.value = engineForm.value.model
    }

    // 刷新引擎状态确认同步
    try {
      const er = await getEngineConfig()
      engineSynced.value = er.data.synced !== false
      fileEngine.value = er.data.file_config?.TRANSLATE_ENGINE || ''
      fileModel.value = (er.data.file_config?.TRANSLATE_ENGINE === 'ollama'
        ? er.data.file_config?.MODEL : er.data.file_config?.VLLM_MODEL) || ''
    } catch (_) {}

    ElMessage.success('模型切换成功，Worker 将在 10 秒内自动加载新模型')
  } catch (e) {
    const msg = e.response?.data?.detail || e.response?.data?.message || '切换失败'
    applyMsg.value = msg
    applyMsgType.value = 'error'
    ElMessage.error(msg)
  } finally {
    applying.value = false
  }
}

const resetForm = () => {
  engineForm.value.engine = currentEngine.value
  engineForm.value.model = currentEngine.value === 'ollama' ? currentOllamaModel.value : currentVllmModel.value
  compatResult.value = null
  applyMsg.value = ''
}

// ── 下载对话框 ──
const showDownloadDialog = () => {
  downloadModel.value = engineForm.value.model
  downloadStatus.value = 'pulling'
  downloadProgress.value = 0
  downloadMessage.value = '正在连接 Ollama 服务...'
  downloadVisible.value = true
  startDownload()
}

const startDownload = async () => {
  try {
    const r = await pullModel({
      engine: engineForm.value.engine,
      model: engineForm.value.model
    })
    downloadTaskId = r.data.task_id
    downloadMessage.value = r.data.message

    // 如果是 vLLM，直接完成
    if (engineForm.value.engine === 'vllm') {
      downloadStatus.value = 'done'
      downloadProgress.value = 100
      downloadMessage.value = r.data.message
      return
    }

    // 轮询进度
    pollProgress()
  } catch (e) {
    downloadStatus.value = 'failed'
    downloadMessage.value = e.response?.data?.detail || '启动下载失败'
  }
}

const pollProgress = () => {
  downloadTimer = setInterval(async () => {
    try {
      const r = await getPullProgress(downloadTaskId)
      downloadProgress.value = r.data.progress
      downloadMessage.value = r.data.message

      if (r.data.status === 'done') {
        downloadStatus.value = 'done'
        downloadProgress.value = 100
        stopPolling()
        // 刷新模型列表
        await loadModels()
      } else if (r.data.status === 'failed') {
        downloadStatus.value = 'failed'
        stopPolling()
      }
    } catch (e) {
      // 忽略轮询错误
    }
  }, 2000)
}

const stopPolling = () => {
  if (downloadTimer) {
    clearInterval(downloadTimer)
    downloadTimer = null
  }
}

const onDownloadDone = () => {
  downloadVisible.value = false
  ElMessage.success('模型下载完成，可以应用配置了')
}

const retryDownload = () => {
  downloadStatus.value = 'pulling'
  downloadProgress.value = 0
  downloadMessage.value = '重新开始下载...'
  startDownload()
}

// ── 生命周期 ──
let taskRefreshTimer = null
onMounted(() => {
  loadConcurrency()
  loadModels()
  loadTasks()
  taskRefreshTimer = setInterval(loadTasks, 5000)  // 每5秒刷新进行中任务
})

onUnmounted(() => {
  stopPolling()
  if (taskRefreshTimer) clearInterval(taskRefreshTimer)
})
</script>

<style scoped>
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 15px;
  font-weight: 600;
}
.task-section {
  margin-top: 20px;
}
.task-section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.task-section-title {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}
.header-right-info {
  display: flex;
  align-items: center;
  gap: 8px;
}
.gpu-badge {
  font-size: 13px;
  color: #10b981;
  font-weight: 500;
}
.apply-msg {
  margin-top: 10px;
  padding: 8px 16px;
  border-radius: 6px;
  font-size: 13px;
}
.apply-msg.success {
  background: #ecfdf5;
  color: #10b981;
  border: 1px solid #b7eb8f;
}
.apply-msg.error {
  background: #fff2f0;
  color: #ef4444;
  border: 1px solid #fecaca;
}
</style>
