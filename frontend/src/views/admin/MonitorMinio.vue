<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span>MinIO 存储监控</span>
          <el-radio-group v-model="timeRange" size="small" @change="ld">
            <el-radio-button label="5m">5分钟</el-radio-button>
            <el-radio-button label="30m">30分钟</el-radio-button>
            <el-radio-button label="1h">1小时</el-radio-button>
            <el-radio-button label="6h">6小时</el-radio-button>
            <el-radio-button label="24h">24小时</el-radio-button>
          </el-radio-group>
        </div>
      </template>
      <el-row :gutter="12">
        <el-col :span="8">
          <div class="mc" style="background:linear-gradient(135deg,#eff6ff,#dbeafe)">
            <div class="mt">Bucket</div>
            <div class="mv">{{ rt.bucket || '?' }}</div>
            <el-tag :type="rt.bucket_exists ? 'success' : 'danger'" size="small">{{ rt.bucket_exists ? '存在' : '不存在' }}</el-tag>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="mc" style="background:linear-gradient(135deg,#ecfdf5,#d1fae5)">
            <div class="mt">对象总数</div>
            <div class="mv">{{ rt.object_count || 0 }}<small> 个</small></div>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="mc" style="background:linear-gradient(135deg,#fffbeb,#fde68a)">
            <div class="mt">存储总量</div>
            <div class="mv">{{ rt.total_size_mb || 0 }}<small> MB</small></div>
          </div>
        </el-col>
      </el-row>
      <el-row :gutter="12" style="margin-top:12px">
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">对象数量趋势</div>
            <LineChart :data="objData" color="#10b981" suffix="" :width="chartW" :height="180" :maxValue="Math.max(10,...objData)*1.2" :timeLabels="timeLabels" />
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="hover" class="chart-card">
            <div class="cl">存储大小趋势 (MB)</div>
            <LineChart :data="sizeData" color="#f59e0b" suffix="MB" :width="chartW" :height="180" :maxValue="Math.max(10,...sizeData)*1.2" :timeLabels="timeLabels" />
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
const objData = ref([])
const sizeData = ref([])
const timeLabels = ref([])
const rt = ref({})

const tm = { '5m': 5, '30m': 30, '1h': 60, '6h': 360, '24h': 1440 }

const lr = async () => { try { const r = await getMetrics(); rt.value = r.data.minio || {} } catch (e) { console.error(e) } }
const ld = async () => {
  try {
    const r = await getMetricsHistory({ metric_type: 'minio', minutes: tm[timeRange.value] || 30 })
    const data = Array.isArray(r.data?.data) ? r.data.data : []
    objData.value = data.map(d => d.objects || 0)
    sizeData.value = data.map(d => d.size_mb || 0)
    timeLabels.value = data.map(d => { const t = new Date(d.time); return t.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) })
  } catch (e) { console.error(e) }
}

let t
const handleResize = () => { chartW.value = Math.max(260, Math.min((window.innerWidth - 380) / 2 - 24, 400)) }
const startPolling = () => { if (!t) t = setInterval(() => { lr(); ld() }, 15000) }
const stopPolling = () => { if (t) { clearInterval(t); t = null } }
onMounted(() => { handleResize(); lr(); ld(); startPolling(); window.addEventListener('resize', handleResize) })
onActivated(() => { lr(); ld(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling(); window.removeEventListener('resize', handleResize) })
</script>

<style scoped>
.card-header { display: flex; justify-content: space-between; align-items: center }
.mc { padding: 16px 20px; border-radius: 8px }
.mt { font-size: 13px; color: #8c8c8c; margin-bottom: 4px }
.mv { font-size: 28px; font-weight: 700; color: #262626 }
.mv small { font-size: 13px; font-weight: 400; color: #8c8c8c }
.chart-card { margin: 0 !important }
.chart-card :deep(.el-card__body) { padding: 12px 16px 8px }
.cl { font-size: 13px; font-weight: 600; color: #595959; margin-bottom: 4px }
</style>
