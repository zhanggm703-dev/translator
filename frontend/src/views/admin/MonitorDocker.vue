<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>Docker 容器监控</span>
          <el-radio-group v-model="timeRange" size="small" @change="loadHistory">
            <el-radio-button label="5m">5分钟</el-radio-button>
            <el-radio-button label="30m">30分钟</el-radio-button>
            <el-radio-button label="1h">1小时</el-radio-button>
            <el-radio-button label="6h">6小时</el-radio-button>
            <el-radio-button label="24h">24小时</el-radio-button>
          </el-radio-group>
        </div>
      </template>

      <el-alert v-if="!dockerOk" type="warning" :closable="false" show-icon style="margin-bottom:16px">
        <template #title>Docker socket 未挂载，无法采集容器性能数据</template>
      </el-alert>

      <!-- 概览卡片 -->
      <el-row :gutter="16" v-if="containers.length">
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
            <div class="metric-title">容器总数</div>
            <div class="metric-value">{{ containers.length }}</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
            <div class="metric-title">运行中</div>
            <div class="metric-value">{{ runningCount }}</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#fffbeb,#fde68a)">
            <div class="metric-title">CPU 合计</div>
            <div class="metric-value">{{ totalCpu }}<small>%</small></div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="metric-card" style="background:linear-gradient(135deg,#f5f3ff,#ede9fe)">
            <div class="metric-title">内存合计</div>
            <div class="metric-value">{{ totalMem }}<small>MB</small></div>
          </div>
        </el-col>
      </el-row>

      <el-divider v-if="containers.length" />

      <!-- 每个容器的卡片 + 曲线 -->
      <div v-for="ct in containers" :key="ct.name" style="margin-bottom:20px">
        <el-row :gutter="8" style="margin-bottom:8px">
          <el-col :span="6">
            <div class="ct-name">
              <span class="ct-dot" :class="ct.state==='running'?'dot-ok':'dot-err'" />
              {{ ct.name }}
              <el-tag :type="ct.state==='running'?'success':'danger'" size="small" effect="dark" style="margin-left:8px">
                {{ ct.state==='running'?'运行中':'已停止' }}
              </el-tag>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="mini-metric" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
              <span class="mini-label">CPU</span>
              <span class="mini-val">{{ ct.cpu || 0 }}%</span>
            </div>
          </el-col>
          <el-col :span="6">
            <div class="mini-metric" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
              <span class="mini-label">内存</span>
              <span class="mini-val">{{ ct.mem_mb || 0 }}<small>MB</small></span>
              <span class="mini-sub">/ {{ ct.mem_limit_mb || 0 }}MB ({{ ct.mem_pct || 0 }}%)</span>
            </div>
          </el-col>
          <el-col :span="5">
            <div class="mini-metric" style="background:linear-gradient(135deg,#f5f3ff,#ede9fe)">
              <span class="mini-label">网络 RX/TX (MB)</span>
              <span class="mini-val">{{ (ct.net_rx||0).toFixed(1) }} / {{ (ct.net_tx||0).toFixed(1) }}</span>
            </div>
          </el-col>
          <el-col :span="2">
            <div class="mini-metric" :style="'background:'+(ct.restart_count>0?'linear-gradient(135deg,#fef2f2,#fecaca)':'linear-gradient(135deg,#ecfdf5,#d1fae5)')">
              <span class="mini-label">重启次数</span>
              <span class="mini-val" :style="{color: ct.restart_count>0?'#ef4444':'#10b981'}">{{ ct.restart_count || 0 }}</span>
            </div>
          </el-col>
        </el-row>

        <!-- 曲线图 -->
        <el-row :gutter="12" v-if="ct.state==='running'">
          <el-col :span="6">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">CPU %</div>
              <LineChart :data="ctCpuData(ct.name)" color="#3b82f6" suffix="%" :width="chartW/2" :height="80"
                :maxValue="Math.max(2, ...(ctCpuData(ct.name)||[0]))*1.5" :timeLabels="ctTimeLabels(ct.name)" />
            </el-card>
          </el-col>
          <el-col :span="6">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">内存 %</div>
              <LineChart :data="ctMemData(ct.name)" color="#f59e0b" suffix="%" :width="chartW/2" :height="80"
                :maxValue="Math.max(5, ...(ctMemData(ct.name)||[0]))*1.2" :timeLabels="ctTimeLabels(ct.name)" />
            </el-card>
          </el-col>
          <el-col :span="6">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">网络 RX/TX</div>
              <LineChart :data="ctNetRxData(ct.name)" color="#10b981" suffix=" KB/s" :width="chartW/2" :height="80"
                :maxValue="Math.max(1, ...(ctNetRxData(ct.name)||[0]))*1.5" :timeLabels="ctTimeLabels(ct.name)" />
              <LineChart :data="ctNetTxData(ct.name)" color="#ef4444" suffix=" KB/s" :width="chartW/2" :height="80"
                :maxValue="Math.max(1, ...(ctNetTxData(ct.name)||[0]))*1.5" :timeLabels="ctTimeLabels(ct.name)" style="margin-top:4px" />
            </el-card>
          </el-col>
          <el-col :span="6">
            <el-card shadow="hover" class="chart-card">
              <div class="chart-label">磁盘 R/W</div>
              <LineChart :data="ctBlockRData(ct.name)" color="#8b5cf6" suffix=" KB/s" :width="chartW/2" :height="80"
                :maxValue="Math.max(1, ...(ctBlockRData(ct.name)||[0]))*1.5" :timeLabels="ctTimeLabels(ct.name)" />
              <LineChart :data="ctBlockWData(ct.name)" color="#ec4899" suffix=" KB/s" :width="chartW/2" :height="80"
                :maxValue="Math.max(1, ...(ctBlockWData(ct.name)||[0]))*1.5" :timeLabels="ctTimeLabels(ct.name)" style="margin-top:4px" />
            </el-card>
          </el-col>
        </el-row>
      </div>

      <el-empty v-if="!containers.length && dockerOk" description="暂无容器数据" :image-size="80" />
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { getMetrics, getContainerMetrics } from '@/api/admin'
import LineChart from '@/components/LineChart.vue'

const timeRange = ref('30m')
const chartW = ref(400)
const timeLabels = ref([])
const dockerOk = ref(false)
const rawContainers = ref([])
const ctHistory = ref({})

// 直接使用后端返回的实时容器列表
const containers = computed(() => {
  return rawContainers.value.map(c => ({
    ...c,
    state: c.status || 'running',  // 后端返回 status
  }))
})

const runningCount = computed(() => containers.value.filter(c => c.state === 'running').length)
const totalCpu = computed(() => containers.value.reduce((s, c) => s + (c.cpu || 0), 0).toFixed(1))
const totalMem = computed(() => containers.value.reduce((s, c) => s + (c.mem_mb || 0), 0).toFixed(0))

// 每容器历史数据缓存（直接从后端 5s 采样取）
const ctDataCache = computed(() => {
  const cache = {}
  for (const [name, points] of Object.entries(ctHistory.value)) {
    if (!points.length) continue
    const cpu = [], mem = [], times = [], netRx = [], netTx = [], blockR = [], blockW = []
    for (let i = 0; i < points.length; i++) {
      const p = points[i]
      cpu.push(p.cpu || 0)
      mem.push(p.mem_pct || 0)
      times.push(p.ts)
      // 累计值转为速率 (KB/s) — 用相邻两点差值
      if (i > 0) {
        const dt = p.ts - points[i-1].ts
        if (dt > 0) {
          netRx.push(Math.max(0, Math.round((p.net_rx - points[i-1].net_rx) * 1024 / dt * 10) / 10))
          netTx.push(Math.max(0, Math.round((p.net_tx - points[i-1].net_tx) * 1024 / dt * 10) / 10))
          blockR.push(Math.max(0, Math.round((p.block_r - points[i-1].block_r) * 1024 / dt * 10) / 10))
          blockW.push(Math.max(0, Math.round((p.block_w - points[i-1].block_w) * 1024 / dt * 10) / 10))
        } else {
          netRx.push(0); netTx.push(0); blockR.push(0); blockW.push(0)
        }
      } else {
        netRx.push(0); netTx.push(0); blockR.push(0); blockW.push(0)
      }
    }
    cache[name] = { cpu, mem, times, netRx, netTx, blockR, blockW }
  }
  return cache
})

const ctCpuData = (name) => ctDataCache.value[name]?.cpu || []
const ctMemData = (name) => ctDataCache.value[name]?.mem || []
const ctNetRxData = (name) => ctDataCache.value[name]?.netRx || []
const ctNetTxData = (name) => ctDataCache.value[name]?.netTx || []
const ctBlockRData = (name) => ctDataCache.value[name]?.blockR || []
const ctBlockWData = (name) => ctDataCache.value[name]?.blockW || []
const ctTimeLabels = (name) => {
  const times = ctDataCache.value[name]?.times || []
  if (times.length <= 5) return times.map(ts => {
    const t = new Date(ts * 1000)
    return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  })
  // Show first, last, and 3 evenly-spaced labels
  const step = Math.floor(times.length / 4)
  return times.filter((_, i) => i === 0 || i % step === 0 || i === times.length - 1).map(ts => {
    const t = new Date(ts * 1000)
    return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  })
}

const tm = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const loadHistory = async () => {
  try {
    const mins = tm[timeRange.value] || 30
    const r = await getContainerMetrics(mins)
    const data = r.data
    // containers = realtime list
    rawContainers.value = data.containers || []
    dockerOk.value = data.containers && data.containers.length > 0
    // history = { container_name: [{ts, cpu, mem_pct, ...}, ...] }
    if (data.history) {
      ctHistory.value = data.history
      // 提取时间标签
      const allTimes = new Set()
      Object.values(data.history).forEach(arr => arr.forEach(p => allTimes.add(p.ts)))
      timeLabels.value = [...allTimes].sort().map(ts => {
        const t = new Date(ts * 1000)
        return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
      })
    }
  } catch (e) { console.error(e); dockerOk.value = false }
}

const loadRealtime = async () => {
  try {
    const r = await getMetrics()
    dockerOk.value = r.data.docker?.available || false
  } catch (e) { console.error(e); dockerOk.value = false }
}

let timer
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }
const startPolling = () => { if (!timer) timer = setInterval(() => { loadRealtime(); loadHistory() }, 15000) }
const stopPolling = () => { if (timer) { clearInterval(timer); timer = null } }
onMounted(() => {
  handleResize()
  loadRealtime()
  loadHistory()
  startPolling()
  window.addEventListener('resize', handleResize)
})
onActivated(() => { loadRealtime(); loadHistory(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling(); window.removeEventListener('resize', handleResize) })
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }
.metric-card { padding: 20px; border-radius: 8px }
.metric-title { font-size: 13px; color: #8c8c8c; margin-bottom: 4px }
.metric-value { font-size: 30px; font-weight: 700; color: #262626 }
.metric-value small { font-size: 14px; font-weight: 400; color: #8c8c8c }
.ct-name { font-weight: 600; font-size: 15px; display: flex; align-items: center }
.ct-dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; margin-right: 8px; flex-shrink: 0 }
.dot-ok { background: #10b981; box-shadow: 0 0 4px #10b981 }
.dot-err { background: #ef4444; box-shadow: 0 0 4px #ef4444 }
.mini-metric { padding: 12px 16px; border-radius: 6px }
.mini-label { font-size: 12px; color: #8c8c8c; display: block; margin-bottom: 2px }
.mini-val { font-size: 20px; font-weight: 700; color: #262626 }
.mini-val small { font-size: 12px; font-weight: 400; color: #8c8c8c }
.mini-sub { font-size: 11px; color: #bfbfbf; margin-left: 6px }
.chart-label { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px; padding-left: 4px }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
</style>
