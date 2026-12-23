<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <!-- GPU 不可用时 -->
    <el-card v-if="!gpuAvailable" shadow="hover">
      <el-empty description="无可用 GPU">
        <template #image>
          <el-icon :size="60" color="#c0c4cc"><Cpu /></el-icon>
        </template>
        <span style="color:#909399;font-size:13px">当前宿主机未检测到 NVIDIA GPU</span>
      </el-empty>
    </el-card>

    <!-- GPU 可用时 -->
    <template v-if="gpuAvailable">
      <!-- 实时 GPU 卡片 -->
      <el-row :gutter="12">
        <el-col :span="8" v-for="(gpu, i) in gpus" :key="i">
          <el-card shadow="hover">
            <template #header>
              <div class="card-header">
                <span>GPU {{ gpu.index }} — {{ gpu.name || 'NVIDIA' }}</span>
                <el-tag :type="gpu.temp > 80 ? 'danger' : gpu.temp > 65 ? 'warning' : 'success'" size="small">
                  {{ gpu.temp }}°C
                </el-tag>
              </div>
            </template>
            <div class="gpu-row">
              <div class="gpu-metric">
                <div class="gpu-label">GPU 使用率</div>
                <div class="gpu-value">{{ gpu.gpu_util }}<small>%</small></div>
                <el-progress :percentage="gpu.gpu_util" :stroke-width="6" :show-text="false" color="#3b82f6" />
              </div>
              <div class="gpu-metric" style="margin-top:8px">
                <div class="gpu-label">显存 {{ gpu.mem_used_mb }} / {{ gpu.mem_total_mb }} MB</div>
                <div class="gpu-value">{{ gpu.mem_percent }}<small>%</small></div>
                <el-progress :percentage="gpu.mem_percent" :stroke-width="6" :show-text="false" color="#8b5cf6" />
              </div>
            </div>
          </el-card>
        </el-col>
      </el-row>

      <!-- 历史曲线 -->
      <el-card shadow="hover" style="margin-top:12px">
        <template #header>
          <div class="card-header">
            <span>GPU 历史趋势</span>
            <el-radio-group v-model="timeRange" size="small" @change="loadHistory">
              <el-radio-button label="5m">5分钟</el-radio-button>
              <el-radio-button label="30m">30分钟</el-radio-button>
              <el-radio-button label="1h">1小时</el-radio-button>
              <el-radio-button label="6h">6小时</el-radio-button>
              <el-radio-button label="24h">24小时</el-radio-button>
            </el-radio-group>
          </div>
        </template>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">GPU 使用率</div>
              <LineChart :data="gpuUtilData" color="#3b82f6" suffix="%" :width="chartW" :height="180" :maxValue="100" :timeLabels="timeLabels" />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">显存使用率</div>
              <LineChart :data="gpuMemData" color="#8b5cf6" suffix="%" :width="chartW" :height="180" :maxValue="100" :timeLabels="timeLabels" />
            </el-card>
          </el-col>
        </el-row>
        <el-row :gutter="12" style="margin-top:12px">
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">GPU 温度</div>
              <LineChart :data="gpuTempData" color="#ef4444" suffix="°C" :width="chartW" :height="180" :maxValue="Math.max(90,...gpuTempData)*1.2" :timeLabels="timeLabels" />
            </el-card>
          </el-col>
        </el-row>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { getMetrics, getMetricsHistory } from '@/api/admin'
import { Cpu } from '@element-plus/icons-vue'
import LineChart from '@/components/LineChart.vue'

const gpuAvailable = ref(false)
const gpus = ref([])
const timeRange = ref('30m')
const chartW = ref(400)
const gpuUtilData = ref([])
const gpuMemData = ref([])
const gpuTempData = ref([])
const timeLabels = ref([])

const timeMap = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const loadRealtime = async () => {
  try {
    const r = await getMetrics()
    const gpu = r.data.gpu || {}
    gpuAvailable.value = gpu.available || false
    gpus.value = (gpu.gpus || []).map((g, i) => ({ ...g, index: i }))
  } catch (e) { console.error(e) }
}

const loadHistory = async () => {
  if (!gpuAvailable.value) return
  const mins = timeMap[timeRange.value] || 30
  try {
    const r = await getMetricsHistory({ metric_type: 'gpu', minutes: mins })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    gpuUtilData.value = data.map(d => d.gpu0_util || 0)
    gpuMemData.value = data.map(d => d.gpu0_mem || 0)
    gpuTempData.value = data.map(d => d.gpu0_temp || 0)
    timeLabels.value = data.map(d => {
      const t = new Date(d.time)
      return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    })
  } catch (e) { console.error(e) }
}

let timer
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }
const startPolling = () => { if (!timer) timer = setInterval(loadRealtime, 15000) }
const stopPolling = () => { if (timer) { clearInterval(timer); timer = null } }
onMounted(() => {
  handleResize()
  loadRealtime()
  loadHistory()
  startPolling()
  window.addEventListener('resize', handleResize)
})
onActivated(() => { loadRealtime(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling(); window.removeEventListener('resize', handleResize) })
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }
.gpu-metric .gpu-label { font-size: 13px; color: #8c8c8c; margin-bottom: 2px }
.gpu-metric .gpu-value { font-size: 28px; font-weight: 700; color: #262626 }
.gpu-metric .gpu-value small { font-size: 13px; font-weight: 400; color: #8c8c8c }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.chart-label { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
</style>
