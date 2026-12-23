<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>Redis 性能监控</span>
          <el-radio-group v-model="timeRange" size="small" @change="ld">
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
        <el-col :span="4"><div class="mc"><div class="mt">版本</div><div class="mv">{{ rt.version || '?' }}</div></div></el-col>
        <el-col :span="4"><div class="mc"><div class="mt">运行天数</div><div class="mv">{{ rt.uptime_days || 0 }}</div></div></el-col>
        <el-col :span="4"><div class="mc"><div class="mt">内存</div><div class="mv">{{ rt.used_memory_mb || 0 }}<small>MB</small></div><div class="ms">峰值 {{ rt.used_memory_peak_mb || 0 }}MB</div></div></el-col>
        <el-col :span="4"><div class="mc"><div class="mt">命中率</div><div class="mv">{{ rt.hit_rate || 0 }}<small>%</small></div></div></el-col>
        <el-col :span="4"><div class="mc"><div class="mt">连接数</div><div class="mv">{{ rt.connected_clients || 0 }}</div><div class="ms">累计 {{ rt.total_connections || 0 }}</div></div></el-col>
        <el-col :span="4"><div class="mc"><div class="mt">命令数</div><div class="mv">{{ rt.total_commands || 0 }}</div></div></el-col>
      </el-row>
      <!-- 第二行：碎片率 + QPS + 阻塞 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="6">
          <div class="mc" :style="'background:'+(rt.fragmentation_ratio > 1.5 ? 'linear-gradient(135deg,#fef2f2,#fecaca)' : 'linear-gradient(135deg,#ecfdf5,#d1fae5)')">
            <div class="mt">内存碎片率</div>
            <div class="mv" :style="{color: rt.fragmentation_ratio > 1.5 ? '#ef4444' : '#10b981'}">{{ rt.fragmentation_ratio || 0 }}</div>
            <div class="ms">{{ rt.fragmentation_ratio > 1.5 ? '⚠ 偏高，建议重启' : '正常' }}</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
            <div class="mt">瞬时 QPS</div>
            <div class="mv">{{ rt.ops_per_sec || 0 }}<small>/s</small></div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="mc" :style="'background:'+(rt.blocked_clients > 1 ? 'linear-gradient(135deg,#fef2f2,#fecaca)' : rt.blocked_clients === 1 ? 'linear-gradient(135deg,#fffbe6,#fff1b8)' : 'linear-gradient(135deg,#ecfdf5,#d1fae5)')">
            <div class="mt">阻塞客户端</div>
            <div class="mv" :style="{color: rt.blocked_clients > 1 ? '#ef4444' : '#10b981'}">{{ rt.blocked_clients || 0 }}</div>
            <div class="ms">{{ rt.blocked_clients > 1 ? '⚠ 偏高' : rt.blocked_clients === 1 ? 'Celery BRPOP' : '正常' }}</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="mc" style="background:linear-gradient(135deg,#f5f3ff,#ede9fe)">
            <div class="mt">过期/淘汰 Key</div>
            <div class="mv">{{ rt.expired_keys || 0 }}<small>/{{ rt.evicted_keys || 0 }}</small></div>
          </div>
        </el-col>
      </el-row>
      <!-- 曲线图 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">内存使用 (MB)</div>
            <LineChart :data="memData" color="#f59e0b" suffix="MB" :width="chartW" :height="180" :maxValue="Math.max(5,...memData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">QPS</div>
            <LineChart :data="opsData" color="#3b82f6" suffix="" :width="chartW" :height="180" :maxValue="Math.max(10,...opsData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">客户端连接数</div>
            <LineChart :data="clientData" color="#06b6d4" suffix="" :width="chartW" :height="180" :maxValue="Math.max(5,...clientData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">碎片率趋势</div>
            <LineChart :data="fragData" color="#8b5cf6" suffix="" :width="chartW" :height="180" :maxValue="Math.max(2,...fragData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { getMetrics, getMetricsHistory } from '@/api/admin'
import LineChart from '@/components/LineChart.vue'

const timeRange = ref('30m')
const chartW = ref(400)
const memData = ref([])
const clientData = ref([])
const opsData = ref([])
const fragData = ref([])
const timeLabels = ref([])
const rt = ref({})

const tm = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const lr = async () => { try { const r = await getMetrics(); rt.value = r.data.redis || {} } catch (e) { console.error(e) } }
const ld = async () => {
  try {
    const mins = tm[timeRange.value] || 30
    const r = await getMetricsHistory({ metric_type: 'redis', minutes: mins })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    memData.value = data.map(d => d.memory_mb || 0)
    clientData.value = data.map(d => d.clients || 0)
    opsData.value = data.map(d => d.ops_per_sec || 0)
    fragData.value = data.map(d => d.frag_ratio || 1.0)
    timeLabels.value = data.map(d => { const t = new Date(d.time); return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) })
  } catch (e) { console.error(e) }
}

let t
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }
const startPolling = () => { if (!t) t = setInterval(() => { lr(); ld() }, 10000) }
const stopPolling = () => { if (t) { clearInterval(t); t = null } }
onMounted(() => { handleResize(); lr(); ld(); startPolling(); window.addEventListener('resize', handleResize) })
onActivated(() => { lr(); ld(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling(); window.removeEventListener('resize', handleResize) })
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }
.mc { padding: 14px 16px; border-radius: 8px; background: #fafafa }
.mt { font-size: 12px; color: #8c8c8c; margin-bottom: 2px }
.mv { font-size: 24px; font-weight: 700; color: #262626 }
.mv small { font-size: 12px; font-weight: 400; color: #8c8c8c }
.ms { font-size: 11px; color: #bfbfbf; margin-top: 2px }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.cl { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
</style>
