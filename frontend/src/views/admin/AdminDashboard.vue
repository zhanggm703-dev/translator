<!-- Organization: zhanggaoming -->
<template>
  <div class="dashboard">
    <!-- 实时概览卡片 -->
    <el-row :gutter="16" class="stat-row">
      <el-col :span="4">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#eff6ff"><el-icon :size="28" color="#3b82f6"><Cpu /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ metrics.system?.cpu_percent || 0 }}<small>%</small></div>
              <div class="stat-label">CPU 使用率</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#fffbeb"><el-icon :size="28" color="#f59e0b"><Monitor /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ metrics.system?.memory_percent || 0 }}<small>%</small></div>
              <div class="stat-label">内存 {{ formatGB(metrics.system?.memory_used_mb) }}/{{ formatGB(metrics.system?.memory_total_mb) }}GB</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#ecfdf5"><el-icon :size="28" color="#10b981"><FolderOpened /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ metrics.system?.disk_percent || 0 }}<small>%</small></div>
              <div class="stat-label">磁盘 {{ formatGB(metrics.system?.disk_used_mb) }}/{{ formatGB(metrics.system?.disk_total_mb) }}GB</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#ecfdf5"><el-icon :size="28" color="#10b981"><Odometer /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ metrics.requests?.rpm || 0 }}<small>rpm</small></div>
              <div class="stat-label">错误率 {{ metrics.requests?.error_rate || 0 }}%</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#f5f3ff"><el-icon :size="28" color="#8b5cf6"><Connection /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ ollamaStatus }}<small></small></div>
              <div class="stat-label">Ollama | 平均 {{ metrics.ollama?.avg_response_time || 0 }}s</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4" v-if="metrics.gpu?.available">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#e6fffb"><el-icon :size="28" color="#06b6d4"><Cpu /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ metrics.gpu?.gpus?.[0]?.gpu_util || 0 }}<small>%</small></div>
              <div class="stat-label">GPU {{ metrics.gpu?.gpus?.[0]?.mem_percent || 0 }}% 显存 | {{ metrics.gpu?.gpus?.[0]?.temperature || 0 }}°C</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 运营统计卡片 -->
    <el-row :gutter="16" class="stat-row" style="margin-top:16px">
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#eff6ff"><el-icon :size="28" color="#3b82f6"><TrendCharts /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ dailyTotal }}<small>条</small></div>
              <div class="stat-label">近7天翻译量</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#ecfdf5"><el-icon :size="28" color="#10b981"><CircleCheck /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ dailyDone }}<small>条</small></div>
              <div class="stat-label">近7天完成</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#fffbeb"><el-icon :size="28" color="#f59e0b"><DataAnalysis /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ memoryStats.hit_rate || 0 }}<small>%</small></div>
              <div class="stat-label">记忆库命中率 ({{ memoryStats.hits }}/{{ memoryStats.queries }})</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'20px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#f5f3ff"><el-icon :size="28" color="#8b5cf6"><Timer /></el-icon></div>
            <div class="stat-body">
              <div class="stat-value">{{ ollamaAvg || '-' }}<small>s</small></div>
              <div class="stat-label">Ollama 平均耗时 {{ vllmAvg ? '| vLLM ' + vllmAvg + 's' : '' }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 近7天翻译量趋势 -->
    <el-card class="chart-section" shadow="hover" style="margin-top:16px">
      <template #header><span>近7天翻译量趋势</span></template>
      <el-row :gutter="12">
        <el-col :span="24">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">每日翻译任务 (总数 / 完成 / 失败)</div>
            <LineChart :data="dailyTotalData" color="#3b82f6" suffix="" :width="chartWide" :height="180" :maxValue="Math.max(5,...dailyTotalData)*1.2" :timeLabels="dailyLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">完成</div>
            <LineChart :data="dailyDoneData" color="#10b981" suffix="" :width="chartWidth" :height="140" :maxValue="Math.max(5,...dailyDoneData)*1.2" :timeLabels="dailyLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">失败</div>
            <LineChart :data="dailyFailedData" color="#ef4444" suffix="" :width="chartWidth" :height="140" :maxValue="Math.max(2,...dailyFailedData)*1.2" :timeLabels="dailyLabels" />
          </el-card>
        </el-col>
      </el-row>
    </el-card>

    <!-- 时间选择 + 曲线图 -->
    <el-card class="chart-section" shadow="hover">
      <template #header>
        <div class="chart-header">
          <span>系统资源趋势</span>
          <div>
            <el-radio-group v-model="timeRange" size="small" @change="loadDashboard">
              <el-radio-button label="5m">5分钟</el-radio-button>
              <el-radio-button label="30m">30分钟</el-radio-button>
              <el-radio-button label="1h">1小时</el-radio-button>
              <el-radio-button label="6h">6小时</el-radio-button>
              <el-radio-button label="24h">24小时</el-radio-button>
            </el-radio-group>
            <el-button type="primary" size="small" style="margin-left:12px" @click="openPromDashboard">
              Prometheus 大盘
            </el-button>
          </div>
        </div>
      </template>
      <el-row :gutter="12">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">CPU</div>
            <LineChart :data="cpuData" color="#3b82f6" suffix="%" :width="chartWidth" :height="160" :maxValue="100" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">内存</div>
            <LineChart :data="memData" color="#f59e0b" suffix="%" :width="chartWidth" :height="160" :maxValue="100" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">请求 (RPM)</div>
            <LineChart :data="rpmData" color="#10b981" suffix="" :width="chartWidth" :height="160" :maxValue="Math.max(10,...rpmData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-title">Ollama 响应 (秒)</div>
            <LineChart :data="ollamaData" color="#8b5cf6" suffix="s" :width="chartWidth" :height="160" :maxValue="Math.max(5,...ollamaData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
    </el-card>

    <!-- 服务状态 -->
    <el-card class="chart-card" shadow="hover">
      <template #header><span>服务状态</span></template>
      <el-row :gutter="16">
        <el-col :span="6" v-for="svc in services" :key="svc.name">
          <div class="service-item">
            <el-tag :type="svc.ok ? 'success' : 'danger'" effect="dark" size="small">{{ svc.ok ? '正常' : '异常' }}</el-tag>
            <span class="service-name">{{ svc.label }}</span>
            <span class="service-detail">{{ svc.detail }}</span>
          </div>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { Cpu, Monitor, Odometer, Connection, FolderOpened, TrendCharts, CircleCheck, DataAnalysis, Timer } from '@element-plus/icons-vue'
import LineChart from '@/components/LineChart.vue'
import { getDashboard, getDailyStats, getMemoryStats } from '@/api/admin'

const metrics = ref({})
const timeRange = ref('30m')
const chartWidth = ref(400)
const chartWide = ref(760)
const cpuData = ref([]), memData = ref([]), rpmData = ref([]), ollamaData = ref([])
const timeLabels = ref([])

// ── 运营统计 ──
const dailyStats = ref([])
const dailyLabels = ref([])
const dailyTotalData = ref([])
const dailyDoneData = ref([])
const dailyFailedData = ref([])
const memoryStats = ref({ queries: 0, hits: 0, hit_rate: 0 })

const dailyTotal = computed(() => dailyStats.value.reduce((s, d) => s + d.total, 0))
const dailyDone = computed(() => dailyStats.value.reduce((s, d) => s + d.done, 0))
const ollamaAvg = computed(() => {
  const t = metrics.value.ollama?.avg_response_time
  return t !== undefined && t !== null ? t.toFixed(2) : null
})
const vllmAvg = computed(() => {
  const t = metrics.value.vllm?.avg_elapsed
  return t !== undefined && t !== null && t > 0 ? t.toFixed(2) : null
})

const ollamaStatus = computed(() => metrics.value.ollama?.available ? '运行中' : '离线')

const formatGB = (mb) => {
  if (!mb && mb !== 0) return '?'
  return (mb / 1024).toFixed(1)
}

function openPromDashboard() {
  window.open('http://' + window.location.hostname + ':9091/consoles/dashboard.html', '_blank')
}

const services = computed(() => {
  const m = metrics.value
  return [
    { name:'ollama', label:'Ollama', ok:m.ollama?.available, detail: (m.ollama?.parameter_size||'?') + ' / ' + (m.ollama?.avg_response_time||0)+'s' },
    { name:'redis', label:'Redis', ok:m.redis?.available, detail: 'v'+(m.redis?.version||'?')+' / '+(m.redis?.used_memory_mb||0)+'MB' },
    { name:'minio', label:'MinIO', ok:m.minio?.available, detail: (m.minio?.object_count||0)+'对象 / '+(m.minio?.total_size_mb||0)+'MB' },
    { name:'docker', label:'Docker', ok:m.docker?.available, detail: Array.isArray(m.docker?.containers) ? m.docker.containers.map(c=>c.name).join(', ')||'无数据' : '无数据' },
  ]
})

const timeMap = { '5m':5, '30m':30, '1h':60, '6h':360, '24h':1440 }

const loadDashboard = async () => {
  try {
    const r = await getDashboard(timeMap[timeRange.value] || 30)
    const d = r.data
    metrics.value = d.realtime || {}
    // 历史曲线
    const hist = d.history || {}
    cpuData.value = hist.cpu || []
    memData.value = hist.mem_percent || []
    rpmData.value = hist.rpm || []
    ollamaData.value = hist.ollama_avg || []
    timeLabels.value = (hist.ts || []).map(t => {
      return new Date(t * 1000).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    })
  } catch (e) { console.error(e) }
}

const loadRealtime = async () => {
  try { const r = await getMetrics(); metrics.value = r.data } catch (e) { console.error(e) }
}

const loadHistory = async () => {
  const mins = timeMap[timeRange.value] || 30
  try {
    const [sys, req, oll] = await Promise.all([
      getMetricsHistory({metric_type:'system',minutes:mins}),
      getMetricsHistory({metric_type:'requests',minutes:mins}),
      getMetricsHistory({metric_type:'ollama',minutes:mins}),
    ])
    const sysData = Array.isArray(sys.data?.data) ? sys.data.data : []
    cpuData.value = sysData.map(d=>d.cpu||0)
    memData.value = sysData.map(d=>d.memory||0)
    timeLabels.value = sysData.map(d => {
      const t = new Date(d.time)
      return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    })
    rpmData.value = (Array.isArray(req.data?.data) ? req.data.data : []).map(d=>d.rpm||0)
    ollamaData.value = (Array.isArray(oll.data?.data) ? oll.data.data : []).map(d=>d.avg_time||0)
  } catch (e) { console.error(e) }
}

const loadDailyStats = async () => {
  try {
    const r = await getDailyStats()
    dailyStats.value = r.data
    dailyLabels.value = r.data.map(d => d.date)
    dailyTotalData.value = r.data.map(d => d.total)
    dailyDoneData.value = r.data.map(d => d.done)
    dailyFailedData.value = r.data.map(d => d.failed)
  } catch (e) { console.error(e) }
}

const loadMemoryStats = async () => {
  try {
    const r = await getMemoryStats()
    memoryStats.value = r.data
  } catch (e) { console.error(e) }
}

let timerRealtime, timerHistory, timerDaily
const handleResize = () => {
  chartWidth.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 380))
  chartWide.value = Math.max(360, Math.min(window.innerWidth - 380 - 24, 760))
}

const startTimers = () => {
  loadDashboard(); loadDailyStats(); loadMemoryStats()
  timerRealtime = setInterval(loadDashboard, 30000)  // 30s 统一刷新
  timerHistory = setInterval(loadDashboard, 30000)
  timerDaily = setInterval(() => { loadDailyStats(); loadMemoryStats() }, 300000)
}

const stopTimers = () => {
  if (timerRealtime) { clearInterval(timerRealtime); timerRealtime = null }
  if (timerHistory) { clearInterval(timerHistory); timerHistory = null }
  if (timerDaily) { clearInterval(timerDaily); timerDaily = null }
}

onMounted(() => {
  handleResize()
  startTimers()
  window.addEventListener('resize', handleResize)
})

onActivated(() => { startTimers() })
onDeactivated(() => { stopTimers() })

onUnmounted(() => {
  stopTimers()
  window.removeEventListener('resize', handleResize)
})
</script>

<style scoped>
.stat-row { margin-left: 0 !important; margin-right: 0 !important; align-items: stretch }
.stat-row > .el-col { display: flex }
.stat-row > .el-col > .el-card { flex: 1; display: flex; flex-direction: column }
.stat-row > .el-col > .el-card > :deep(.el-card__body) { flex: 1 }
.stat-card { display:flex; align-items:center; gap:16px }
.stat-icon { width:52px; height:52px; border-radius:14px; display:flex; align-items:center; justify-content:center; font-size:24px; box-shadow: 0 4px 12px rgba(0,0,0,.08) }
.stat-value { font-size:28px; font-weight:700; color:#303133 }
.stat-value small { font-size:14px; font-weight:400; color:#606266 }
.stat-label { font-size:13px; color:#606266; margin-top:2px }
.chart-section { margin-top:16px }
.chart-header { display:flex; justify-content:space-between; align-items:center }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.chart-title { font-size:13px; font-weight:600; color:#606266; margin-bottom:4px; padding-left:4px }
.service-item { display:flex; align-items:center; gap:8px; padding:8px 0 }
</style>
