<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>宿主机性能</span>
          <el-radio-group v-model="timeRange" size="small" @change="loadData">
            <el-radio-button label="5m">5分钟</el-radio-button>
            <el-radio-button label="30m">30分钟</el-radio-button>
            <el-radio-button label="1h">1小时</el-radio-button>
            <el-radio-button label="6h">6小时</el-radio-button>
            <el-radio-button label="24h">24小时</el-radio-button>
          </el-radio-group>
        </div>
      </template>

      <!-- 第一行：实时指标卡片 -->
      <el-row :gutter="12">
        <el-col :span="4">
          <div class="metric-card cpu-bg">
            <div class="metric-title">CPU</div>
            <div class="metric-value">{{ latest.cpu || 0 }}<small>%</small></div>
            <el-progress :percentage="latest.cpu || 0" :stroke-width="6" :show-text="false" color="#3b82f6" />
          </div>
        </el-col>
        <el-col :span="4">
          <div class="metric-card mem-bg">
            <div class="metric-title">内存</div>
            <div class="metric-value">{{ latest.memory || 0 }}<small>%</small></div>
            <div class="metric-sub">{{ formatGB(latest.memory_used_mb) }} / {{ formatGB(latest.memory_total) }} GB</div>
            <el-progress :percentage="latest.memory || 0" :stroke-width="6" :show-text="false" color="#f59e0b" />
          </div>
        </el-col>
        <el-col :span="4">
          <div class="metric-card swap-bg">
            <div class="metric-title">Swap</div>
            <div class="metric-value">{{ latest.swap || 0 }}<small>%</small></div>
            <el-progress :percentage="latest.swap || 0" :stroke-width="6" :show-text="false" color="#ff7a45" />
          </div>
        </el-col>
        <el-col :span="4">
          <div class="metric-card disk-bg">
            <div class="metric-title">磁盘</div>
            <div class="metric-value">{{ latest.disk || 0 }}<small>%</small></div>
            <div class="metric-sub">{{ formatGB(latest.disk_used_mb) }} / {{ formatGB(latest.disk_total) }} GB</div>
            <el-progress :percentage="latest.disk || 0" :stroke-width="6" :show-text="false" color="#10b981" />
          </div>
        </el-col>
        <el-col :span="4">
          <div class="metric-card load-bg">
            <div class="metric-title">系统负载</div>
            <div class="metric-value" style="font-size:20px">{{ latest.load_1m || 0 }} / {{ latest.load_5m || 0 }} / {{ latest.load_15m || 0 }}</div>
            <div class="metric-sub">1m / 5m / 15m</div>
          </div>
        </el-col>
        <el-col :span="4">
          <div class="metric-card net-bg">
            <div class="metric-title">网络</div>
            <div class="metric-value">{{ formatRate(latest.net_sent) }}<small> ↑</small></div>
            <div class="metric-sub">{{ formatRate(latest.net_recv) }} ↓</div>
          </div>
        </el-col>
      </el-row>

      <!-- 曲线图 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">CPU 使用率</div>
            <LineChart :data="cpuData" color="#3b82f6" suffix="%" :width="chartW" :height="180" :maxValue="100" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">IO 等待</div>
            <LineChart :data="ioData" color="#ff7a45" suffix="%" :width="chartW" :height="180" :maxValue="Math.max(5,...ioData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">内存使用率</div>
            <LineChart :data="memData" color="#f59e0b" suffix="%" :width="chartW" :height="180" :maxValue="100" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">Swap 使用率</div>
            <LineChart :data="swapData" color="#ef4444" suffix="%" :width="chartW" :height="180" :maxValue="100" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">磁盘使用率</div>
            <LineChart :data="diskData" color="#10b981" suffix="%" :width="chartW" :height="180" :maxValue="100" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">系统负载 (1m)</div>
            <LineChart :data="loadDataCh" color="#8b5cf6" suffix="" :width="chartW" :height="180" :maxValue="Math.max(1,...loadDataCh)*1.5" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">网络发送</div>
            <LineChart :data="netSent" color="#8b5cf6" suffix="" :width="chartW" :height="180" :maxValue="Math.max(1,...netSent)*1.2" :timeLabels="timeLabels" autoBandwidth />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="chart-label">网络接收</div>
            <LineChart :data="netRecv" color="#06b6d4" suffix="" :width="chartW" :height="180" :maxValue="Math.max(1,...netRecv)*1.2" :timeLabels="timeLabels" autoBandwidth />
          </el-card>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { getMetricsHistory } from '@/api/admin'
import LineChart from '@/components/LineChart.vue'

const timeRange = ref('30m')
const chartW = ref(400)
const cpuData = ref([]), memData = ref([]), diskData = ref([]), swapData = ref([])
const loadDataCh = ref([]), ioData = ref([])
const netSent = ref([]), netRecv = ref([])
const timeLabels = ref([])
const rawData = ref([])

const timeMap = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const formatRate = (bytesPerSec) => {
  if (!bytesPerSec) return '0 B/s'
  if (bytesPerSec >= 1048576) return (bytesPerSec / 1048576).toFixed(1) + ' MB/s'
  if (bytesPerSec >= 1024) return (bytesPerSec / 1024).toFixed(1) + ' KB/s'
  return bytesPerSec + ' B/s'
}

const formatGB = (mb) => {
  if (!mb) return '0'
  return (mb / 1024).toFixed(1)
}

const latest = computed(() => {
  if (rawData.value.length) return rawData.value[rawData.value.length - 1]
  return {}
})

const loadData = async () => {
  try {
    const mins = timeMap[timeRange.value] || 30
    const r = await getMetricsHistory({ metric_type: 'system', minutes: mins })
    rawData.value = Array.isArray(r.data?.data) ? r.data.data : []
    cpuData.value = rawData.value.map(d => d.cpu || 0)
    memData.value = rawData.value.map(d => d.memory || 0)
    diskData.value = rawData.value.map(d => d.disk || 0)
    swapData.value = rawData.value.map(d => d.swap || 0)
    loadDataCh.value = rawData.value.map(d => d.load_1m || 0)
    ioData.value = rawData.value.map(d => d.iowait || 0)
    netSent.value = rawData.value.map(d => d.net_sent || 0)
    netRecv.value = rawData.value.map(d => d.net_recv || 0)
    timeLabels.value = rawData.value.map(d => {
      const t = new Date(d.time)
      return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    })
  } catch (e) { console.error(e) }
}

let timer
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }
const startPolling = () => { if (!timer) timer = setInterval(loadData, 15000) }
const stopPolling = () => { if (timer) { clearInterval(timer); timer = null } }
onMounted(() => {
  handleResize()
  loadData()
  startPolling()
  window.addEventListener('resize', handleResize)
})
onActivated(() => { loadData(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling(); window.removeEventListener('resize', handleResize) })
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }
.metric-card { padding: 16px 20px; border-radius: 8px }
.cpu-bg { background: linear-gradient(135deg, #eff6ff, #dbeafe) }
.mem-bg { background: linear-gradient(135deg, #fffbeb, #fde68a) }
.swap-bg { background: linear-gradient(135deg, #fef2f2, #ffd8bf) }
.disk-bg { background: linear-gradient(135deg, #ecfdf5, #d1fae5) }
.load-bg { background: linear-gradient(135deg, #f5f3ff, #ede9fe) }
.net-bg { background: linear-gradient(135deg, #e6fffb, #b5f5ec) }
.metric-title { font-size: 13px; color: #8c8c8c; margin-bottom: 2px }
.metric-value { font-size: 28px; font-weight: 700; color: #262626 }
.metric-value small { font-size: 13px; font-weight: 400; color: #8c8c8c }
.metric-sub { font-size: 11px; color: #8c8c8c; margin-top: 1px }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.chart-label { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
</style>
