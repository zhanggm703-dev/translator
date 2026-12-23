<!-- Organization: zhanggaoming -->
<template>
  <div class="history-page">
    <el-card>
      <el-table :data="tasks" v-loading="loading" stripe>
        <el-table-column prop="filename" label="文件/任务名" min-width="200" show-overflow-tooltip />
        <el-table-column prop="type" label="类型" width="100" />
        <el-table-column prop="status" label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" width="100">
          <template #default="{ row }">
            <el-progress :percentage="row.progress || 0" :status="row.status === 'failed' ? 'exception' : undefined" />
          </template>
        </el-table-column>
        <el-table-column prop="error" label="错误信息" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.error || '-' }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="280">
          <template #default="{ row }">
            <el-button v-if="row.status === 'done'" size="small" type="primary" @click="downloadTask(row)">下载</el-button>
            <el-button v-if="row.status === 'failed'" size="small" type="success" @click="handleRetry(row)">重试</el-button>
            <el-button
              v-if="row.status !== 'running' && row.status !== 'queued'"
              size="small"
              type="danger"
              @click="deleteTask(row)"
            >删除</el-button>
            <el-button
              v-if="row.status === 'running' || row.status === 'queued'"
              size="small"
              type="warning"
              @click="cancelTask(row)"
            >取消</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @size-change="loadTasks"
          @current-change="loadTasks"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getTasks, deleteTask, downloadResultBlob, saveBlobResponse, retryTask } from '@/api/translate'

const loading = ref(false)
const tasks = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)

const loadTasks = async () => {
  if (loading.value) return
  loading.value = true
  try {
    const res = await getTasks({
      skip: (currentPage.value - 1) * pageSize.value,
      limit: pageSize.value,
      type: 'document',
    })
    tasks.value = res.data.items
    total.value = res.data.total
  } catch (err) {
    ElMessage.error('加载任务列表失败')
  } finally {
    loading.value = false
  }
}

const downloadTask = async (row) => {
  try {
    const res = await downloadResultBlob(row.id)
    saveBlobResponse(res, `translated_${row.filename || row.id}`)
  } catch (e) {
    ElMessage.error('下载失败')
  }
}

const deleteTask = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除这个任务吗？', '确认删除', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch (e) { console.error(e);
    return
  }
  try {
    await deleteTask(row.id)
    ElMessage.success('任务已删除')
    loadTasks()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '删除失败')
  }
}

const cancelTask = async (row) => {
  try {
    await ElMessageBox.confirm('确定要取消这个任务吗？', '确认取消', {
      confirmButtonText: '取消任务',
      cancelButtonText: '返回',
      type: 'warning',
    })
  } catch (e) { console.error(e);
    return
  }
  try {
    await deleteTask(row.id)
    ElMessage.success('任务已取消')
    loadTasks()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '取消失败')
  }
}

const handleRetry = async (row) => {
  try {
    await retryTask(row.id)
    ElMessage.success('已重新提交翻译')
    loadTasks()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '重试失败')
  }
}

const statusType = (status) => {
  const map = { queued: 'info', running: 'warning', paused: '', done: 'success', failed: 'danger' }
  return map[status] || 'info'
}

const statusLabel = (status) => {
  const map = { queued: '排队中', running: '运行中', paused: '已暂停', done: '已完成', failed: '失败' }
  return map[status] || status
}

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleString('zh-CN')
}

onMounted(loadTasks)
</script>

<style scoped>
.pagination-wrap {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
