<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>Ollama 性能监控</span>
          <el-radio-group v-model="timeRange" size="small" @change="loadData">
            <el-radio-button label="5m">5分钟</el-radio-button>
            <el-radio-button label="30m">30分钟</el-radio-button>
            <el-radio-button label="1h">1小时</el-radio-button>
            <el-radio-button label="6h">6小时</el-radio-button>
            <el-radio-button label="24h">24小时</el-radio-button>
          </el-radio-group>
        </div>
      </template>
      <!-- 第一行 -->
      <el-row :gutter="12">
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
            <div class="metric-title">模型状态</div>
            <el-tag :type="rt.available ? 'success' : 'danger'" size="small">{{ rt.available ? '运行中' : '离线' }}</el-tag>
            <div class="metric-sub">{{ rt.parameter_size || rt.model || '未知' }}</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
            <div class="metric-title">平均响应</div>
            <div class="metric-value">{{ rt.avg_response_time || 0 }}<small>s</small></div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#fffbeb,#fde68a)">
            <div class="metric-title">最长响应</div>
            <div class="metric-value">{{ rt.max_response_time || 0 }}<small>s</small></div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#f5f3ff,#ede9fe)">
            <div class="metric-title">总调用次数</div>
            <div class="metric-value">{{ rt.total_calls || 0 }}<small>次</small></div>
          </div>
        </el-col>
      </el-row>
      <!-- 第二行：模型信息 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="8">
          <div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
            <div class="mt">模型名称</div>
            <div class="mv" style="font-size:16px">{{ rt.model || '?' }}</div>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="mc" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
            <div class="mt">参数量 / 家族</div>
            <div class="mv">{{ rt.parameter_size || '?' }}<small> {{ rt.model_family || '' }}</small></div>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="mc" style="background:linear-gradient(135deg,#fffbeb,#fde68a)">
            <div class="mt">模型文件大小</div>
            <div class="mv">{{ formatSize(rt.model_size) }}</div>
          </div>
        </el-col>
      </el-row>
      <!-- 曲线图 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">平均响应时间 (秒)</div>
            <LineChart :data="avgData" color="#10b981" suffix="s" :width="chartW" :height="180" :maxValue="Math.max(5,...avgData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">最长响应时间 (秒)</div>
            <LineChart :data="maxData" color="#ef4444" suffix="s" :width="chartW" :height="180" :maxValue="Math.max(5,...maxData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { getMetrics, getMetricsHistory } from '@/api/admin'
import LineChart from '@/components/LineChart.vue'

const timeRange = ref('30m')
const chartW = ref(400)
const avgData = ref([])
const maxData = ref([])
const timeLabels = ref([])
const rt = ref({})

const timeMap = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const formatSize = (bytes) => {
  if (!bytes || bytes === 0) return '?'
  if (bytes >= 1073741824) return (bytes / 1073741824).toFixed(1) + ' GB'
  return (bytes / 1048576).toFixed(0) + ' MB'
}

const loadRealtime = async () => {
  try { const r = await getMetrics(); rt.value = r.data.ollama || {} } catch (e) { console.error(e) }
}
const loadData = async () => {
  try {
    const mins = timeMap[timeRange.value] || 30
    const r = await getMetricsHistory({ metric_type: 'ollama', minutes: mins })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    avgData.value = data.map(d => d.avg_time || 0)
    maxData.value = data.map(d => d.max_time || 0)
    timeLabels.value = data.map(d => {
      const t = new Date(d.time)
      return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    })
  } catch (e) { console.error(e) }
}

let timer
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }
const startPolling = () => { if (!timer) timer = setInterval(() => { loadRealtime(); loadData() }, 10000) }
const stopPolling = () => { if (timer) { clearInterval(timer); timer = null } }
onMounted(() => {
  handleResize()
  loadRealtime(); loadData()
  startPolling()
  window.addEventListener('resize', handleResize)
})
onActivated(() => { loadRealtime(); loadData(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling(); window.removeEventListener('resize', handleResize) })
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }
.metric-card { padding: 16px 20px; border-radius: 8px }
.metric-title { font-size: 13px; color: #8c8c8c; margin-bottom: 4px }
.metric-value { font-size: 28px; font-weight: 700; color: #262626 }
.metric-value small { font-size: 13px; font-weight: 400; color: #8c8c8c }
.metric-sub { font-size: 12px; color: #8c8c8c; margin-top: 2px }
.mc { padding: 14px 16px; border-radius: 8px }
.mt { font-size: 12px; color: #8c8c8c; margin-bottom: 2px }
.mv { font-size: 24px; font-weight: 700; color: #262626 }
.mv small { font-size: 12px; font-weight: 400; color: #8c8c8c }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.chart-label { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
</style>
