<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header><span>请求统计</span></template>
      <el-row :gutter="12">
        <el-col :span="4"><div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)"><div class="mt">总请求</div><div class="mv">{{ rt.total || 0 }}</div></div></el-col>
        <el-col :span="4"><div class="mc" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)"><div class="mt">RPM</div><div class="mv">{{ rt.rpm || 0 }}</div></div></el-col>
        <el-col :span="4"><div class="mc" style="background:linear-gradient(135deg,#fffbeb,#fde68a)"><div class="mt">QPS</div><div class="mv">{{ rt.qps || 0 }}</div></div></el-col>
        <el-col :span="4"><div class="mc" :style="'background:linear-gradient(135deg,'+(rt.error_rate>5?'#fef2f2,#fecaca':'#ecfdf5,#d1fae5')+')'"><div class="mt">错误率</div><div class="mv" :style="{color:rt.error_rate>5?'#ef4444':'#10b981'}">{{ rt.error_rate || 0 }}<small>%</small></div></div></el-col>
        <el-col :span="4"><div class="mc" style="background:linear-gradient(135deg,#f5f3ff,#ede9fe)"><div class="mt">成功</div><div class="mv">{{ rt.success || 0 }}</div></div></el-col>
        <el-col :span="4"><div class="mc" style="background:linear-gradient(135deg,#fef2f2,#fecaca)"><div class="mt">错误</div><div class="mv" style="color:#ef4444">{{ rt.errors || 0 }}</div></div></el-col>
      </el-row>
      <!-- 状态码分布 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="6"><div class="mc" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)"><div class="mt">2xx 成功</div><div class="mv">{{ rt.status_2xx || 0 }}</div></div></el-col>
        <el-col :span="6"><div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)"><div class="mt">3xx 重定向</div><div class="mv">{{ rt.status_3xx || 0 }}</div></div></el-col>
        <el-col :span="6"><div class="mc" :style="'background:'+(rt.status_4xx>0?'linear-gradient(135deg,#fffbeb,#fde68a)':'linear-gradient(135deg,#fafafa,#f0f0f0)')"><div class="mt">4xx 客户端错误</div><div class="mv" :style="{color: rt.status_4xx>0?'#f59e0b':'#8c8c8c'}">{{ rt.status_4xx || 0 }}</div></div></el-col>
        <el-col :span="6"><div class="mc" :style="'background:'+(rt.status_5xx>0?'linear-gradient(135deg,#fef2f2,#fecaca)':'linear-gradient(135deg,#fafafa,#f0f0f0)')"><div class="mt">5xx 服务端错误</div><div class="mv" :style="{color: rt.status_5xx>0?'#ef4444':'#8c8c8c'}">{{ rt.status_5xx || 0 }}</div></div></el-col>
      </el-row>
      <!-- 曲线图 -->
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="24">
          <div class="card-header" style="margin-bottom:8px">
            <span class="cl">请求趋势</span>
            <el-radio-group v-model="timeRange" size="small" @change="ld">
              <el-radio-button label="5m">5分钟</el-radio-button>
              <el-radio-button label="30m">30分钟</el-radio-button>
              <el-radio-button label="1h">1小时</el-radio-button>
              <el-radio-button label="6h">6小时</el-radio-button>
              <el-radio-button label="24h">24小时</el-radio-button>
            </el-radio-group>
          </div>
        </el-col>
      </el-row>
      <el-row :gutter="12">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">每分钟请求 (RPM)</div>
            <LineChart :data="rpmData" color="#3b82f6" suffix="" :width="chartW" :height="180" :maxValue="Math.max(10,...rpmData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">错误率 (%)</div>
            <LineChart :data="errData" color="#ef4444" suffix="%" :width="chartW" :height="180" :maxValue="Math.max(10,...errData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
      </el-row>
      <el-divider />
      <div class="cl">Top API 路径</div>
      <el-table :data="rt.top_paths || []" size="small" style="margin-top:6px">
        <el-table-column prop="path" label="路径" />
        <el-table-column prop="count" label="请求数" width="100" />
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'
import { getMetrics, getMetricsHistory } from '@/api/admin'
import LineChart from '@/components/LineChart.vue'

const timeRange = ref('30m')
const chartW = ref(400)
const rpmData = ref([])
const errData = ref([])
const timeLabels = ref([])
const rt = ref({})

const tm = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const lr = async () => { try { const r = await getMetrics(); rt.value = r.data.requests || {} } catch (e) { console.error(e) } }
const ld = async () => {
  try {
    const mins = tm[timeRange.value] || 30
    const r = await getMetricsHistory({ metric_type: 'requests', minutes: mins })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    rpmData.value = data.map(d => d.rpm || 0)
    errData.value = data.map(d => d.error_rate || 0)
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
.mc { padding: 14px 16px; border-radius: 8px }
.mt { font-size: 12px; color: #8c8c8c; margin-bottom: 2px }
.mv { font-size: 24px; font-weight: 700; color: #262626 }
.mv small { font-size: 12px; font-weight: 400; color: #8c8c8c }
.cl { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
.card-header { display: flex; justify-content: space-between; align-items: center }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
</style>
