<!-- Organization: zhanggaoming -->
<template>
  <div class="admin-logs">
    <el-card class="toolbar-card">
      <el-row :gutter="16" align="middle">
        <el-col :span="6">
          <el-input v-model="searchUsername" placeholder="搜索用户名" clearable @clear="loadLogs" @keyup.enter="loadLogs">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
        </el-col>
        <el-col :span="5">
          <el-select v-model="filterAction" placeholder="操作类型" clearable @change="loadLogs">
            <el-option-group label="用户操作">
              <el-option label="登录" value="login" />
              <el-option label="文本翻译" value="translate_text" />
              <el-option label="文档翻译" value="translate_doc" />
            </el-option-group>
            <el-option-group label="任务生命周期">
              <el-option label="文档翻译开始" value="task_doc_start" />
              <el-option label="文档翻译进行中" value="task_doc_stage" />
              <el-option label="文档翻译完成" value="task_doc_done" />
              <el-option label="文档翻译取消" value="task_doc_cancelled" />
              <el-option label="文档翻译失败" value="task_doc_error" />
              <el-option label="文本翻译失败" value="task_text_error" />
            </el-option-group>
            <el-option-group label="管理操作">
              <el-option label="创建用户" value="create_user" />
              <el-option label="修改用户" value="update_user" />
              <el-option label="启用用户" value="enable_user" />
              <el-option label="禁用用户" value="disable_user" />
              <el-option label="重置密码" value="reset_password" />
              <el-option label="删除用户" value="delete_user" />
              <el-option label="切换引擎" value="switch_engine" />
              <el-option label="并发控制" value="update_concurrency" />
              <el-option label="强制删除任务" value="force_delete_task" />
            </el-option-group>
          </el-select>
        </el-col>
        <el-col :span="4">
          <el-button @click="loadLogs" :icon="Refresh">刷新</el-button>
        </el-col>
      </el-row>
    </el-card>

    <el-card>
      <el-table :data="logs" v-loading="loading" stripe size="small">
        <el-table-column prop="username" label="操作用户" width="170" show-overflow-tooltip />
        <el-table-column prop="action" label="操作类型" width="130">
          <template #default="{ row }">
            <el-tag :type="actionType(row.action)" size="small" effect="light">{{ actionLabel(row.action) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="详情" min-width="300" show-overflow-tooltip>
          <template #default="{ row }">{{ formatDetail(row) }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 'success' ? 'success' : 'danger'" size="small" effect="light">{{ row.status === 'success' ? '成功' : '失败' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="180">
          <template #default="{ row }">{{ fmt(row.created_at) }}</template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @size-change="loadLogs"
          @current-change="loadLogs"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import { getLogs } from '@/api/admin'
import { formatDateTime } from '@/utils/datetime'

const loading = ref(false)
const logs = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const searchUsername = ref('')
const filterAction = ref('')

const loadLogs = async () => {
  loading.value = true
  try {
    const params = {
      skip: (currentPage.value - 1) * pageSize.value,
      limit: pageSize.value,
    }
    if (searchUsername.value) params.username = searchUsername.value
    if (filterAction.value) params.action = filterAction.value
    const res = await getLogs(params)
    logs.value = res.data.items || []
    total.value = res.data.total || 0
  } catch (err) {
    console.error(err)
  } finally {
    loading.value = false
  }
}

const actionLabel = (action) => {
  const map = {
    login: '登录', logout: '登出',
    create_user: '创建用户', update_user: '修改用户', enable_user: '启用用户',
    disable_user: '禁用用户', reset_password: '重置密码', delete_user: '删除用户',
    switch_engine: '切换引擎', update_concurrency: '并发控制', delete_model: '删除模型',
    translate_text: '文本翻译', translate_doc: '文档翻译', download_result: '下载结果',
    pause_task: '暂停任务', resume_task: '恢复任务', cancel_task: '取消任务',
    delete_task: '删除任务', retry_task: '重试任务', force_delete_task: '强制删除任务',
    task_text_start: '文本翻译开始', task_text_done: '文本翻译完成', task_text_error: '文本翻译失败',
    task_doc_start: '文档翻译开始', task_doc_stage: '文档翻译进行中', task_doc_done: '文档翻译完成',
    task_doc_cancelled: '文档翻译取消', task_doc_error: '文档翻译失败',
  }
  return map[action] || action
}

const actionType = (action) => {
  const map = {
    login: '', logout: '',
    create_user: 'success', update_user: 'warning', enable_user: 'success',
    disable_user: 'danger', reset_password: 'warning', delete_user: 'danger',
    switch_engine: 'primary', update_concurrency: 'primary', delete_model: 'danger',
    translate_text: 'info', translate_doc: 'info', download_result: 'success',
    pause_task: 'warning', resume_task: 'info', cancel_task: 'warning',
    delete_task: 'danger', retry_task: 'warning', force_delete_task: 'danger',
    task_text_start: 'info', task_text_done: 'success', task_text_error: 'danger',
    task_doc_start: 'info', task_doc_stage: 'info', task_doc_done: 'success',
    task_doc_cancelled: 'warning', task_doc_error: 'danger',
  }
  return map[action] !== undefined ? map[action] : 'info'
}

const _stageCN = { parsing: '解析文档', extracting: '提取内容', translating: '翻译内容', restoring: '还原格式', validating: '校验结果', queued: '排队等待' }
// 把后端 detail 转成自然语言，去掉 task_id 等技术噪音（兼容历史旧格式）
const formatDetail = (row) => {
  const d = (row.detail || '').trim()
  if (!d) return '-'
  // download_result 统一格式化：剥掉末尾 task_id，文件名前统一用冒号（含/不含 task_id 都处理）
  if (row.action === 'download_result') {
    const cleaned = d.replace(/\s*task_id=\S+\s*$/, '').trim()
    const dm = cleaned.match(/^下载结果\s*[：:]?\s*(.+)$/)
    return dm ? `下载结果：${dm[1].trim()}` : cleaned
  }
  if (!d.includes('task_id=')) return d  // 新格式已是易读文本，直接展示
  const fileM = d.match(/文件=(.+?)(?:\s+(?:阶段|错误)=|$)/)
  const stageM = d.match(/阶段=(\w+)/)
  const errM = d.match(/错误=(.+)$/)
  const lenM = d.match(/长度=(\d+)/)
  const filename = fileM ? fileM[1].trim() : ''
  const stage = stageM ? (_stageCN[stageM[1]] || stageM[1]) : ''
  const err = errM ? errM[1].trim() : ''
  switch (row.action) {
    case 'task_doc_start': return filename ? `开始翻译文档：${filename}` : '开始翻译文档'
    case 'task_doc_stage': return stage ? `翻译进行中｜${stage}` : '翻译进行中'
    case 'task_doc_done': return filename ? `文档翻译完成：${filename}` : '文档翻译完成'
    case 'task_doc_cancelled': return filename ? `文档翻译已取消：${filename}` : '文档翻译已取消'
    case 'task_doc_error': return `文档翻译失败${filename ? '：' + filename : ''}${err ? '｜' + err : ''}`
    case 'task_text_start': return lenM ? `开始翻译文本（${lenM[1]} 字）` : '开始翻译文本'
    case 'task_text_error': return err ? `文本翻译失败｜${err}` : '文本翻译失败'
    default: return d.replace(/task_id=\S+\s*/g, '').replace(/\s+/g, ' ').trim()
  }
}

const fmt = (s) => formatDateTime(s)

onMounted(loadLogs)
</script>

<style scoped>
.toolbar-card { margin-bottom: 16px }
.pagination-wrap { margin-top: 16px; display: flex; justify-content: flex-end }
</style>
