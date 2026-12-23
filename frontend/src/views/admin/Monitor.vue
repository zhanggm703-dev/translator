<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <!-- 实时概览卡片 -->
    <el-row :gutter="16" class="stat-row">
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#eff6ff"><span class="icon-text" style="color:#3b82f6">CPU</span></div>
            <div class="stat-body">
              <div class="stat-value">{{ m.system?.cpu_percent || 0 }}<small>%</small></div>
              <div class="stat-label">CPU 使用率</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#fffbeb"><span class="icon-text" style="color:#f59e0b">RAM</span></div>
            <div class="stat-body">
              <div class="stat-value">{{ m.system?.memory_percent || 0 }}<small>%</small></div>
              <div class="stat-label">内存 {{ fmt(m.system?.memory_used_mb) }}G / {{ fmt(m.system?.memory_total_mb) }}G</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#ecfdf5"><span class="icon-text" style="color:#10b981">DISK</span></div>
            <div class="stat-body">
              <div class="stat-value">{{ m.system?.disk_percent || 0 }}<small>%</small></div>
              <div class="stat-label">磁盘 {{ fmt(m.system?.disk_used_mb) }}G / {{ fmt(m.system?.disk_total_mb) }}G</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#f5f3ff"><span class="icon-text" style="color:#8b5cf6">QPS</span></div>
            <div class="stat-body">
              <div class="stat-value">{{ m.requests?.rpm || 0 }}<small>/min</small></div>
              <div class="stat-label">请求量 | 错误率 {{ m.requests?.error_rate || 0 }}%</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 第二行 -->
    <el-row :gutter="16" class="stat-row" style="margin-top:12px">
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#eff6ff"><span class="icon-text" style="color:#3b82f6">AI</span></div>
            <div class="stat-body">
              <div class="stat-value" style="font-size:16px">{{ m.ollama?.available ? '在线' : '离线' }}</div>
              <div class="stat-label">Ollama | {{ m.ollama?.model || '?' }}</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#fffbeb"><span class="icon-text" style="color:#f59e0b">DB</span></div>
            <div class="stat-body">
              <div class="stat-value" style="font-size:16px">{{ m.redis?.available ? '在线' : '离线' }}</div>
              <div class="stat-label">Redis v{{ m.redis?.version || '?' }} | {{ m.redis?.used_memory_mb || 0 }}MB</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#ecfdf5"><span class="icon-text" style="color:#10b981">DOC</span></div>
            <div class="stat-body">
              <div class="stat-value" style="font-size:16px">{{ (m.docker?.containers || []).length }}</div>
              <div class="stat-label">Docker 容器</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6" v-if="m.gpu?.available">
        <el-card shadow="hover" :body-style="{padding:'16px'}">
          <div class="stat-card">
            <div class="stat-icon" style="background:#f5f3ff"><span class="icon-text" style="color:#8b5cf6">GPU</span></div>
            <div class="stat-body">
              <div class="stat-value">{{ m.gpu?.gpus?.[0]?.gpu_util || 0 }}<small>%</small></div>
              <div class="stat-label">GPU {{ m.gpu?.gpus?.[0]?.mem_percent || 0 }}% 显存 | {{ m.gpu?.gpus?.[0]?.temperature || 0 }}°C</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 时间范围 -->
    <el-card style="margin-top:16px">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span style="font-weight:600">指标趋势 (Prometheus)</span>
        <div>
          <el-radio-group v-model="timeRange" size="small" @change="loadHistory">
            <el-radio-button label="15m">15分钟</el-radio-button>
            <el-radio-button label="30m">30分钟</el-radio-button>
            <el-radio-button label="1h">1小时</el-radio-button>
            <el-radio-button label="6h">6小时</el-radio-button>
          </el-radio-group>
          <el-button type="primary" size="small" style="margin-left:12px" @click="openPromDashboard">
            打开 Prometheus 大盘
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- 趋势图 -->
    <el-row :gutter="12" style="margin-top:12px">
      <el-col :span="12">
        <el-card shadow="hover" class="chart-card">
          <div class="chart-title">CPU 使用率</div>
          <LineChart :data="cpuHist" color="#3b82f6" suffix="%" :width="chartW" :height="160" :maxValue="100" :timeLabels="timeLabels" />
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="hover" class="chart-card">
          <div class="chart-title">请求量 (RPM)</div>
          <LineChart :data="rpmHist" color="#10b981" suffix="" :width="chartW" :height="160" :maxValue="Math.max(10,...rpmHist)*1.2" :timeLabels="timeLabels" />
        </el-card>
      </el-col>
    </el-row>

    <!-- 第二行趋势 -->
    <el-row :gutter="12" style="margin-top:12px">
      <el-col :span="12">
        <el-card shadow="hover" class="chart-card">
          <div class="chart-title">Redis 内存</div>
          <LineChart :data="redisMemHist" color="#f59e0b" suffix="MB" :width="chartW" :height="160" :maxValue="Math.max(10,...redisMemHist)*1.2" :timeLabels="timeLabels" />
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="hover" class="chart-card">
          <div class="chart-title">Ollama 平均响应 (秒)</div>
          <LineChart :data="ollamaHist" color="#8b5cf6" suffix="s" :width="chartW" :height="160" :maxValue="Math.max(5,...ollamaHist)*1.2" :timeLabels="timeLabels" />
        </el-card>
      </el-col>
    </el-row>

    <!-- 容器列表 -->
    <div v-for="c in containers" :key="c.name" style="margin-top:12px">
      <el-card shadow="hover">
        <template #header>
          <div style="display:flex;align-items:center;gap:12px">
            <span style="font-weight:600;font-size:14px">{{ c.name }}</span>
            <el-tag :type="c.state==='running'?'success':'danger'" size="small">{{ c.state }}</el-tag>
          </div>
        </template>
        <div v-if="c.hasData">
          <el-row :gutter="12">
            <el-col :span="6">
              <el-card shadow="hover" :body-style="{padding:'10px 12px 6px'}">
                <div class="mini-chart-label">CPU %</div>
                <LineChart :data="c.cpuHist||[]" color="#3b82f6" suffix="%" :width="cw(c)" :height="80" :maxValue="Math.max(5,...(c.cpuHist||[]))*1.2" :timeLabels="timeLabels" />
              </el-card>
            </el-col>
            <el-col :span="6">
              <el-card shadow="hover" :body-style="{padding:'10px 12px 6px'}">
                <div class="mini-chart-label">内存 (MB)</div>
                <LineChart :data="c.memHist||[]" color="#f59e0b" suffix="MB" :width="cw(c)" :height="80" :maxValue="Math.max(10,...(c.memHist||[]))*1.2" :timeLabels="timeLabels" />
              </el-card>
            </el-col>
            <el-col :span="6">
              <el-card shadow="hover" :body-style="{padding:'10px 12px 6px'}">
                <div class="mini-chart-label">网络 RX (MB)</div>
                <LineChart :data="c.netRxHist||[]" color="#10b981" suffix="MB" :width="cw(c)" :height="80" :maxValue="Math.max(1,...(c.netRxHist||[]))*1.2" :timeLabels="timeLabels" />
              </el-card>
            </el-col>
            <el-col :span="6">
              <el-card shadow="hover" :body-style="{padding:'10px 12px 6px'}">
                <div class="mini-chart-label">IO 读取 (MB)</div>
                <LineChart :data="c.blockRHist||[]" color="#8b5cf6" suffix="MB" :width="cw(c)" :height="80" :maxValue="Math.max(1,...(c.blockRHist||[]))*1.2" :timeLabels="timeLabels" />
              </el-card>
            </el-col>
          </el-row>
        </div>
        <div v-else style="font-size:12px;color:#c0c4cc;text-align:center;padding:12px">加载中...</div>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import LineChart from '@/components/LineChart.vue'
import { getDashboard } from '@/api/admin'
import axios from 'axios'

const prom = axios.create({ baseURL: '/prometheus' })
const timeRange = ref('30m')
const chartW = ref(400)
const m = ref({})
const containers = ref([])

// 趋势图
const cpuHist = ref([]), rpmHist = ref([]), redisMemHist = ref([]), ollamaHist = ref([]), timeLabels = ref([])
const rangeMap = { '15m': 900, '30m': 1800, '1h': 3600, '6h': 21600 }

const fmt = (mb) => mb ? (mb / 1024).toFixed(1) : '?'
const fmtIo = (mb) => mb > 1024 ? (mb/1024).toFixed(1)+'G' : mb.toFixed(1)+'M'
const containerHistory = {}  // { name: [{ts, cpu, mem, net, block}, ...] }, max 120 points

async function loadData() {
  try {
    const r = await getDashboard(30)
    m.value = r.data.realtime || {}
    const ctrs = r.data.realtime?.docker?.containers || []
    const now = Date.now()
    containers.value = ctrs.map(c => {
      const name = c.name
      // 累积历史采样（每个容器最多保留 120 点 = 30min）
      if (!containerHistory[name]) containerHistory[name] = []
      containerHistory[name].push({
        ts: now,
        cpu: c.cpu || 0,
        mem: c.mem_mb || 0,
        net: c.net_rx || 0,
        block: c.block_r || 0
      })
      if (containerHistory[name].length > 120) containerHistory[name].shift()
      // 从历史数组提取趋势数据
      const hist = containerHistory[name]
      return {
        name, state: c.status || c.state || '?',
        cpu: c.cpu != null ? c.cpu.toFixed(1) + '%' : '-',
        mem: c.mem_mb != null ? c.mem_mb.toFixed(0) + 'MB / ' + (c.mem_limit_mb != null ? c.mem_limit_mb.toFixed(0) + 'MB' : '-') : '-',
        memPct: c.mem_pct != null ? c.mem_pct.toFixed(1) + '%' : '-',
        netIo: c.net_rx != null ? fmtIo(c.net_rx) + ' / ' + fmtIo(c.net_tx) : '-',
        blockIo: c.block_r != null ? fmtIo(c.block_r) + ' / ' + fmtIo(c.block_w) : '-',
        hasData: true,
        cpuHist: hist.map(h => h.cpu),
        memHist: hist.map(h => h.mem),
        netRxHist: hist.map(h => h.net),
        blockRHist: hist.map(h => h.block),
      }
    })
  } catch (e) { console.error(e) }
}

async function loadHistory() {
  try {
    const mins = rangeMap[timeRange.value] || 1800
    const now = Math.floor(Date.now() / 1000)
    const start = now - mins
    const [cpuR, rpmR, redisR, ollamaR] = await Promise.all([
      prom.get('/api/v1/query_range', { params: { query: 'translator_system_cpu_percent', start, end: now, step: 30 } }),
      prom.get('/api/v1/query_range', { params: { query: 'rate(translator_http_requests_total[1m])', start, end: now, step: 30 } }),
      prom.get('/api/v1/query_range', { params: { query: 'translator_redis_memory_mb', start, end: now, step: 30 } }),
      prom.get('/api/v1/query_range', { params: { query: 'translator_ollama_avg_response_seconds', start, end: now, step: 30 } })
    ])
    cpuHist.value = (cpuR.data?.data?.result?.[0]?.values || []).map(v => parseFloat(v[1]))
    rpmHist.value = (rpmR.data?.data?.result?.[0]?.values || []).map(v => Math.round(parseFloat(v[1]) * 60))
    redisMemHist.value = (redisR.data?.data?.result?.[0]?.values || []).map(v => parseFloat(v[1]))
    ollamaHist.value = (ollamaR.data?.data?.result?.[0]?.values || []).map(v => parseFloat(v[1]))
    timeLabels.value = cpuHist.value.map((_, i) => {
      const d = new Date((now - (cpuHist.value.length - 1 - i) * 30) * 1000)
      return d.toLocaleTimeString('zh-CN', {hour:'2-digit',minute:'2-digit'})
    })
  } catch (e) { console.error(e) }
}

function cw(c) { return Math.max(80, Math.min((window.innerWidth - 480) / 4 - 16, 200)) }

function openPromDashboard() {
  window.open('http://' + window.location.hostname + ':9091/consoles/dashboard.html', '_blank')
}

let timer
onMounted(async () => {
  chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400))
  await loadData(); loadHistory()
  timer = setInterval(() => { loadData(); loadHistory() }, 15000)
  window.addEventListener('resize', () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) })
})
onActivated(async () => { loadData(); loadHistory(); timer = setInterval(() => { loadData(); loadHistory() }, 15000) })
onDeactivated(() => { clearInterval(timer) })
onUnmounted(() => { clearInterval(timer) })
</script>

<style scoped>
.stat-row { margin-left: 0 !important; margin-right: 0 !important }
.stat-row > .el-col { display: flex }
.stat-row > .el-col > .el-card { flex: 1 }
.stat-card { display:flex; align-items:center; gap:12px }
.stat-icon { width:44px; height:44px; border-radius:10px; display:flex; align-items:center; justify-content:center; font-weight:700; font-size:13px }
.stat-value { font-size:24px; font-weight:700; color:#303133 }
.stat-value small { font-size:12px; font-weight:400; color:#909399 }
.stat-label { font-size:12px; color:#909399; margin-top:2px }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.chart-title { font-size:13px; font-weight:600; color:#606266; margin-bottom:4px }
.mini-chart-label { font-size:10px; color:#909399; margin-bottom:2px; padding-left:4px }
</style>
