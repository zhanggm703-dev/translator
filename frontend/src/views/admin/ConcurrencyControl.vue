<!-- Organization: zhanggaoming -->
<template>
  <div class="concurrency-page">
    <el-card>
      <template #header>
        <div class="chart-label">文档翻译并发控制</div>
      </template>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        style="margin-bottom: 20px;"
      >
        <template #title>
          设置同时进行文档翻译的最大任务数。超过限制后，新的文档翻译请求会被提示等待。
        </template>
      </el-alert>

      <el-form :inline="true" style="align-items: center;">
        <el-form-item label="最大并发数">
          <el-input-number
            v-model="limit"
            :min="1"
            :max="100"
            :step="1"
            size="large"
            style="width: 200px;"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="saveLimit" size="large">
            保存设置
          </el-button>
        </el-form-item>
      </el-form>

      <el-divider />

      <div class="status-section">
        <el-descriptions title="当前状态" :column="2" border>
          <el-descriptions-item label="并发上限">
            <el-tag type="primary" size="large">{{ currentLimit }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="当前活跃任务">
            <el-tag :type="activeCount >= currentLimit ? 'danger' : 'success'" size="large">
              {{ activeCount }}
            </el-tag>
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
      </div>
    </el-card>

    <el-card class="task-card">
      <template #header>
        <div class="task-list-header">
          <span class="chart-label">进行中的文档翻译任务</span>
          <div class="task-list-actions">
            <span class="auto-refresh-hint">自动刷新 · 5s</span>
            <el-button size="small" :icon="Refresh" @click="loadTasks" :loading="taskLoading">刷新</el-button>
          </div>
        </div>
      </template>

      <el-table
        :data="activeTasks"
        v-loading="taskLoading"
        stripe
        size="small"
        empty-text="当前没有进行中的文档翻译任务"
      >
        <el-table-column prop="username" label="用户" width="120" />
        <el-table-column prop="filename" label="文件" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">{{ row.filename || '-' }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="180">
          <template #default="{ row }">
            <el-progress :percentage="Math.round(row.progress || 0)" :stroke-width="12" />
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="开始时间" width="170">
          <template #default="{ row }">{{ fmt(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button
              type="danger"
              size="small"
              :loading="deletingId === row.task_id"
              @click="handleForceDelete(row)"
            >
              强制删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { getConcurrency, updateConcurrency, getActiveDocTasks, forceDeleteDocTask } from '@/api/admin'

const limit = ref(4)
const currentLimit = ref(4)
const activeCount = ref(0)
const saving = ref(false)

// 进行中任务列表
const activeTasks = ref([])
const taskLoading = ref(false)
const deletingId = ref('')
let refreshTimer = null

const usagePercent = computed(() => {
  if (currentLimit.value === 0) return 0
  return Math.round((activeCount.value / currentLimit.value) * 100)
})

const statusType = (s) => ({
  pending: 'info', queued: 'warning', running: 'primary', paused: 'warning',
}[s] || 'info')

const statusLabel = (s) => ({
  pending: '排队中', queued: '重试排队', running: '翻译中', paused: '已暂停',
}[s] || s)

const fmt = (s) => {
  if (!s) return '-'
  try { return new Date(s).toLocaleString('zh-CN') } catch { return s }
}

const loadConfig = async () => {
  try {
    const res = await getConcurrency()
    limit.value = res.data.limit
    currentLimit.value = res.data.limit
    activeCount.value = res.data.active_count
  } catch (err) {
    ElMessage.error('加载配置失败')
  }
}

const loadTasks = async () => {
  taskLoading.value = true
  try {
    const res = await getActiveDocTasks()
    activeTasks.value = res.data.items || []
    if (res.data.active_count !== undefined) activeCount.value = res.data.active_count
    if (res.data.limit !== undefined) currentLimit.value = res.data.limit
  } catch (err) {
    // 定时刷新时静默失败，不打扰用户
  } finally {
    taskLoading.value = false
  }
}

const saveLimit = async () => {
  if (saving.value) return
  if (!limit.value || limit.value < 1 || limit.value > 100) {
    ElMessage.warning('并发数需在 1-100 之间')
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

const handleForceDelete = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确定要强制删除用户「${row.username}」的任务「${row.filename || row.task_id}」吗？该任务会立即中断。`,
      '强制删除任务',
      { type: 'warning', confirmButtonText: '强制删除', cancelButtonText: '取消' }
    )
  } catch {
    return  // 用户取消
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

onMounted(() => {
  loadConfig()
  loadTasks()
  refreshTimer = setInterval(loadTasks, 5000)  // 每 5 秒自动刷新任务列表
})

onUnmounted(() => {
  if (refreshTimer) clearInterval(refreshTimer)
})
</script>

<style scoped>
.chart-label {
  font-size: 15px;
  font-weight: 600;
}
.status-section {
  margin-top: 8px;
}
.task-card {
  margin-top: 16px;
}
.task-list-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.task-list-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.auto-refresh-hint {
  font-size: 12px;
  color: #909399;
}
</style>
