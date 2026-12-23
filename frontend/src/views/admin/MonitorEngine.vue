<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <!-- ═══════════════════ 引擎性能 ═══════════════════ -->
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>引擎性能</span>
          <el-radio-group v-model="timeRange" size="small" @change="loadHistory">
            <el-radio-button label="5m">5分钟</el-radio-button>
            <el-radio-button label="30m">30分钟</el-radio-button>
            <el-radio-button label="1h">1小时</el-radio-button>
            <el-radio-button label="6h">6小时</el-radio-button>
            <el-radio-button label="24h">24小时</el-radio-button>
          </el-radio-group>
        </div>
      </template>

      <!-- ── Ollama 指标 ── -->
      <template v-if="currentEngine === 'ollama'">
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
              <div class="metric-value">{{ rt.recent_calls || 0 }}<small>次</small></div>
            </div>
          </el-col>
        </el-row>
        <el-row :gutter="12" style="margin-top:12px">
          <el-col :span="12">
            <div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
              <div class="mt">模型名称</div>
              <div class="mv" style="font-size:16px">{{ rt.model || '?' }}</div>
            </div>
          </el-col>
          <el-col :span="12">
            <div class="mc" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
              <div class="mt">参数量</div>
              <div class="mv">{{ rt.parameter_size || '?' }}</div>
            </div>
          </el-col>
        </el-row>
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
      </template>

      <!-- ── vLLM 指标 ── -->
      <template v-if="currentEngine === 'vllm'">
        <el-row :gutter="12">
          <el-col :span="12">
            <div class="metric-card" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
              <div class="metric-title">平均响应</div>
              <div class="metric-value">{{ vrt.avg_response_time || 0 }}<small>s</small></div>
            </div>
          </el-col>
          <el-col :span="12">
            <div class="metric-card" style="background:linear-gradient(135deg,#f5f3ff,#ede9fe)">
              <div class="metric-title">总调用次数</div>
              <div class="metric-value">{{ vrt.recent_calls || 0 }}<small>次</small></div>
            </div>
          </el-col>
        </el-row>
        <el-row :gutter="12" style="margin-top:12px">
          <el-col :span="12">
            <div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
              <div class="mt">vLLM 模型</div>
              <div class="mv" style="font-size:16px">{{ engineConfig.vllm_model || '?' }}</div>
            </div>
          </el-col>
          <el-col :span="12">
            <div class="mc" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
              <div class="mt">API 端点</div>
              <div class="mv" style="font-size:14px">{{ engineConfig.vllm_url || '?' }}</div>
            </div>
          </el-col>
        </el-row>
        <el-row :gutter="12" style="margin-top:12px">
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">平均响应时间 (秒)</div>
              <LineChart :data="vllmAvgData" color="#10b981" suffix="s" :width="chartW" :height="180" :maxValue="Math.max(5,...vllmAvgData)*1.2" :timeLabels="vllmTimeLabels" />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">调用次数</div>
              <LineChart :data="vllmCallData" color="#3b82f6" suffix="" :width="chartW" :height="180" :maxValue="Math.max(10,...vllmCallData)*1.2" :timeLabels="vllmTimeLabels" />
            </el-card>
          </el-col>
        </el-row>
      </template>
    </el-card>

    <!-- ═══════════════════ GPU 性能 ═══════════════════ -->
    <el-card v-if="!gpuAvailable" shadow="hover" style="margin-top:12px">
      <template #header><span>GPU 性能</span></template>
      <el-empty description="无可用 GPU">
        <template #image>
          <el-icon :size="60" color="#c0c4cc"><Cpu /></el-icon>
        </template>
        <span style="color:#909399;font-size:13px">当前宿主机未检测到 NVIDIA GPU  ·  {{ currentEngine === 'ollama' ? 'Ollama 使用 CPU 推理' : 'vLLM 需要 GPU，请检查驱动' }}</span>
      </el-empty>
    </el-card>

    <template v-if="gpuAvailable">
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="8" v-for="(gpu, i) in gpus" :key="i">
          <el-card shadow="hover">
            <template #header>
              <div class="card-header">
                <span>GPU {{ gpu.index }} — {{ gpu.name || 'NVIDIA' }}</span>
                <el-tag :type="gpu.temp > 80 ? 'danger' : gpu.temp > 65 ? 'warning' : 'success'" size="small">{{ gpu.temp }}°C</el-tag>
              </div>
            </template>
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
          </el-card>
        </el-col>
      </el-row>

      <el-card shadow="hover" style="margin-top:12px">
        <template #header><span>GPU 历史趋势</span></template>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">GPU 使用率</div>
              <LineChart :data="gpuUtilData" color="#3b82f6" suffix="%" :width="chartW" :height="160" :maxValue="100" :timeLabels="gpuTimeLabels" />
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">显存使用率</div>
              <LineChart :data="gpuMemData" color="#8b5cf6" suffix="%" :width="chartW" :height="160" :maxValue="100" :timeLabels="gpuTimeLabels" />
            </el-card>
          </el-col>
        </el-row>
        <el-row :gutter="12" style="margin-top:12px">
          <el-col :span="12">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">GPU 温度</div>
              <LineChart :data="gpuTempData" color="#ef4444" suffix="°C" :width="chartW" :height="160" :maxValue="Math.max(90,...gpuTempData)*1.2" :timeLabels="gpuTimeLabels" />
            </el-card>
          </el-col>
        </el-row>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { Cpu } from '@element-plus/icons-vue'
import LineChart from '@/components/LineChart.vue'
import { getEngineConfig, getMetrics, getMetricsHistory } from '@/api/admin'

// ── 引擎检测 ──
const currentEngine = ref('ollama')
const engineConfig = ref({})

const pollEngine = async () => {
  try {
    const r = await getEngineConfig()
    const newEngine = r.data.engine
    if (newEngine !== currentEngine.value) {
      currentEngine.value = newEngine
      engineConfig.value = r.data
      // 引擎切换后重新加载历史和实时数据
      loadRealtime()
      loadHistory()
      loadGpu()
      loadGpuHistory()
    } else {
      engineConfig.value = r.data
    }
  } catch (e) { console.error(e) }
}

// ── Ollama 指标 ──
const rt = ref({})
const timeRange = ref('30m')
const chartW = ref(400)
const avgData = ref([])
const maxData = ref([])
const timeLabels = ref([])

const timeMap = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const loadRealtime = async () => {
  try {
    const r = await getMetrics()
    rt.value = r.data.ollama || {}
    vrt.value = r.data.vllm || {}
  } catch (e) { console.error(e) }
}

const loadHistory = async () => {
  const engine = currentEngine.value
  const metricType = engine === 'ollama' ? 'ollama' : 'vllm'
  const mins = timeMap[timeRange.value] || 30
  try {
    const r = await getMetricsHistory({ metric_type: metricType, minutes: mins })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    if (engine === 'ollama') {
      avgData.value = data.map(d => d.avg_time || 0)
      maxData.value = data.map(d => d.max_time || 0)
      timeLabels.value = data.map(d => new Date(d.time).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }))
    } else {
      vllmAvgData.value = data.map(d => d.avg_time || 0)
      vllmCallData.value = data.map(d => d.total_calls || 0)
      vllmTimeLabels.value = data.map(d => new Date(d.time).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }))
    }
  } catch (e) { console.error(e) }
}

// ── vLLM 指标 ──
const vrt = ref({})
const vllmAvgData = ref([])
const vllmCallData = ref([])
const vllmTimeLabels = ref([])

// ── GPU 指标 ──
const gpuAvailable = ref(false)
const gpus = ref([])
const gpuUtilData = ref([])
const gpuMemData = ref([])
const gpuTempData = ref([])
const gpuTimeLabels = ref([])

const loadGpu = async () => {
  try {
    const r = await getMetrics()
    const gpu = r.data.gpu || {}
    gpuAvailable.value = gpu.available || false
    gpus.value = gpu.gpus || []
  } catch (e) { console.error(e) }
}

const loadGpuHistory = async () => {
  if (!gpuAvailable.value) return
  const mins = timeMap[timeRange.value] || 30
  try {
    const r = await getMetricsHistory({ metric_type: 'gpu', minutes: mins })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    gpuUtilData.value = data.map(d => d.gpu0_util || 0)
    gpuMemData.value = data.map(d => d.gpu0_mem || 0)
    gpuTempData.value = data.map(d => d.gpu0_temp || 0)
    gpuTimeLabels.value = data.map(d => new Date(d.time).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }))
  } catch (e) { console.error(e) }
}

// ── 生命周期 ──
let timer, engineTimer
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }

onMounted(async () => {
  handleResize()
  await pollEngine()
  loadRealtime(); loadHistory(); loadGpu(); loadGpuHistory()
  startTimers()
  window.addEventListener('resize', handleResize)
})

const startTimers = () => {
  timer = setInterval(() => { loadRealtime(); loadHistory(); loadGpu() }, 10000)
  engineTimer = setInterval(pollEngine, 10000)
}
const stopTimers = () => {
  if (timer) { clearInterval(timer); timer = null }
  if (engineTimer) { clearInterval(engineTimer); engineTimer = null }
}
onActivated(() => { startTimers() })
onDeactivated(() => { stopTimers() })

onUnmounted(() => {
  stopTimers()
  window.removeEventListener('resize', handleResize)
})
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }

/* Ollama 样式 */
.metric-card { padding: 16px 20px; border-radius: 8px }
.metric-title { font-size: 13px; color: #8c8c8c; margin-bottom: 4px }
.metric-value { font-size: 28px; font-weight: 700; color: #262626 }
.metric-value small { font-size: 13px; font-weight: 400; color: #8c8c8c }
.metric-sub { font-size: 12px; color: #8c8c8c; margin-top: 2px }
.mc { padding: 14px 16px; border-radius: 8px }
.mt { font-size: 12px; color: #8c8c8c; margin-bottom: 2px }
.mv { font-size: 24px; font-weight: 700; color: #262626 }
.mv small { font-size: 12px; font-weight: 400; color: #8c8c8c }

/* GPU 样式 */
.gpu-metric .gpu-label { font-size: 13px; color: #8c8c8c; margin-bottom: 2px }
.gpu-metric .gpu-value { font-size: 28px; font-weight: 700; color: #262626 }
.gpu-metric .gpu-value small { font-size: 13px; font-weight: 400; color: #8c8c8c }

/* 通用 */
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.chart-label { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
</style>
