<!-- Organization: zhanggaoming -->
<template>
  <div class="page">
    <!-- 语言选择 -->
    <el-card class="toolbar-card">
      <el-form :inline="true">
        <el-form-item label="源语言">
          <el-select v-model="sourceLang" placeholder="自动检测" style="width: 160px;">
            <el-option v-for="lang in LANGUAGE_OPTIONS" :key="lang.value" :label="lang.label" :value="lang.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标语言">
          <el-select v-model="targetLang" style="width: 160px;">
            <el-option v-for="lang in TARGET_LANG_OPTIONS" :key="lang.value" :label="lang.label" :value="lang.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="翻译引擎">
          <el-tag :type="engineStatus.type" size="small">{{ engineStatus.text }}</el-tag>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 输入区域 -->
    <el-card class="translate-input-card">
      <el-input
        v-model="inputText"
        type="textarea"
        :rows="10"
        placeholder="请输入要翻译的文本..."
        resize="none"
        :maxlength="MAX_TEXT_LENGTH"
        show-word-limit
      />
    </el-card>

    <!-- 操作按钮 -->
    <div class="page-actions">
      <el-button type="primary" :loading="loading" :disabled="!inputText.trim()" @click="startTranslate">
        {{ loading ? "翻译中..." : "开始翻译" }}
      </el-button>
      <el-button @click="clear" :disabled="loading">清空</el-button>
      <el-button v-if="result" type="success" @click="copyResult">复制结果</el-button>
      <el-button v-if="loading" type="warning" @click="cancelTranslation">取消翻译</el-button>
    </div>

    <!-- 进度条 -->
    <el-progress v-if="loading" :percentage="progress" :status="progress === 100 ? 'success' : ''" :stroke-width="8" style="margin-bottom:12px" />
    <div v-if="progressDetail" style="color:var(--text-muted);font-size:13px;margin-bottom:16px;">{{ progressDetail }}</div>

    <!-- 翻译结果 -->
    <el-card v-if="result" class="translate-input-card" style="margin-top:0">
      <template #header>
        <div class="chart-label">翻译结果</div>
      </template>
      <div class="result-text">{{ result }}</div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { translateText } from '@/api/translate'
import { getTask, pauseTask } from '@/api/translate'
import client from '@/api/client'

const LANGUAGE_OPTIONS = [
  { value: 'auto', label: '自动检测' },
  { value: 'Chinese', label: '中文' },
  { value: 'English', label: 'English' },
  { value: 'Japanese', label: '日本語' },
  { value: 'Korean', label: '한국어' },
  { value: 'French', label: 'Français' },
  { value: 'German', label: 'Deutsch' },
  { value: 'Spanish', label: 'Español' },
  { value: 'Russian', label: 'Русский' },
  { value: 'Arabic', label: 'العربية' },
]
const TARGET_LANG_OPTIONS = LANGUAGE_OPTIONS.filter(l => l.value !== 'auto')

const MAX_TEXT_LENGTH = 100000
const sourceLang = ref('auto')
const targetLang = ref('Chinese')
const inputText = ref('')
const result = ref('')
const taskId = ref('')
const loading = ref(false)
const progress = ref(0)
const progressDetail = ref('')
let ws = null
let pollTimer = null
let reconnectTimer = null

const engineStatus = ref({ type: 'info', text: '检测中...' })

const checkEngine = async () => {
  try {
    const r = await client.get('/api/health')
    if (r.data.engine_status === 'ok') {
      engineStatus.value = { type: 'success', text: `${r.data.engine || 'ollama'} (正常)` }
    } else {
      engineStatus.value = { type: 'warning', text: `${r.data.engine || '?'} (异常)` }
    }
  } catch {
    engineStatus.value = { type: 'danger', text: '无法连接' }
  }
}

const startTranslate = async () => {
  if (loading.value) return
  if (!targetLang.value) { ElMessage.warning('请选择目标语言'); return }
  loading.value = true; progress.value = 0; result.value = ''; progressDetail.value = ''
  try {
    const r = await translateText(inputText.value, targetLang.value, sourceLang.value)
    taskId.value = r.data.task_id
    progress.value = 10
    progressDetail.value = '任务已创建，等待翻译...'
    connectWS()
    startPoll()
  } catch (err) {
    loading.value = false
    ElMessage.error(err.response?.data?.detail || '创建任务失败')
  }
}

const connectWS = async () => {
  if (!taskId.value) return
  try {
    // P1-1: 先获取一次性短期票据，再连接（不在 URL 使用长期 JWT）
    let ticket = ''
    try {
      const r = await client.post(`/api/tasks/${taskId.value}/ws-ticket`)
      ticket = r.data.ticket
    } catch (e) {
      return
    }
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    ws = new WebSocket(`${protocol}//${location.host}/ws/${taskId.value}?ticket=${encodeURIComponent(ticket)}`)
    ws.onmessage = (e) => {
      try {
        const data = JSON.parse(e.data)
        progress.value = data.progress || progress.value
        if (data.status === 'done' && data.result) {
          result.value = data.result
          loading.value = false
          progress.value = 100
          progressDetail.value = '翻译完成'
          closeWS()
          clearPoll()
        } else if (data.status === 'failed') {
          loading.value = false
          ElMessage.error(data.error || '翻译失败')
          closeWS()
          clearPoll()
        } else if (data.progress) {
          progress.value = data.progress
          progressDetail.value = data.detail || ''
        }
      } catch {}
    }
    ws.onerror = () => { closeWS() }
    ws.onclose = () => {
      if (loading.value && taskId.value) {
        reconnectTimer = setTimeout(connectWS, 3000)
      }
    }
  } catch {}
}

const startPoll = () => {
  clearPoll()
  pollTimer = setInterval(async () => {
    if (!taskId.value || !loading.value) { clearPoll(); return }
    try {
      const r = await getTask(taskId.value)
      const t = r.data
      progress.value = t.progress || progress.value
      progressDetail.value = t.status === 'running' ? `翻译中...` : progressDetail.value
      if (t.status === 'done' && t.result) {
        result.value = t.result
        loading.value = false
        progress.value = 100
        closeWS()
        clearPoll()
      } else if (t.status === 'failed') {
        loading.value = false
        ElMessage.error(t.error || '翻译失败')
        closeWS()
        clearPoll()
      }
    } catch {}
  }, 3000)
}

const closeWS = () => {
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null }
  if (ws) { try { ws.close() } catch {}; ws = null }
}
const clearPoll = () => { if (pollTimer) { clearInterval(pollTimer); pollTimer = null } }

const cancelTranslation = async () => {
  if (!taskId.value) return
  try {
    await pauseTask(taskId.value)
    ElMessage.info('已取消翻译')
  } catch {}
  loading.value = false
  closeWS()
  clearPoll()
}

const copyResult = () => {
  const text = result.value
  if (!text) return
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(() => {
      ElMessage.success('已复制到剪贴板')
    }).catch(() => { fallbackCopy(text) })
  } else {
    fallbackCopy(text)
  }
}

const fallbackCopy = (text) => {
  const ta = document.createElement('textarea')
  ta.value = text
  ta.style.position = 'fixed'; ta.style.left = '-9999px'
  document.body.appendChild(ta)
  ta.select()
  try { document.execCommand('copy'); ElMessage.success('已复制到剪贴板') }
  catch { ElMessage.warning('复制失败，请手动复制') }
  finally { document.body.removeChild(ta) }
}

const clear = () => { inputText.value = ''; result.value = ''; taskId.value = ''; progress.value = 0; loading.value = false; closeWS(); clearPoll() }

onMounted(checkEngine)
onUnmounted(() => { closeWS(); clearPoll() })
</script>

<style scoped>
.page { max-width: 960px; }
.result-text { font-size:15px; line-height:1.8; white-space:pre-wrap; word-break:break-word; color:var(--text-primary) }
</style>
