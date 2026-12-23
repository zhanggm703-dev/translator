<!-- Organization: zhanggaoming -->
<template>
  <div class="monitor-page">
    <el-card shadow="hover">
      <template #header><span>服务状态总览</span></template>
      <el-row :gutter="16">
        <el-col :span="8" v-for="svc in services" :key="svc.name" style="margin-bottom:16px">
          <el-card shadow="hover" :body-style="{ padding: '20px' }">
            <div style="display:flex;align-items:center;gap:12px">
              <div class="status-dot" :class="svc.ok ? 'dot-ok' : 'dot-err'" />
              <div>
                <div style="font-size:15px;font-weight:600">{{ svc.label }}</div>
                <el-tag :type="svc.ok ? 'success' : 'danger'" size="small" effect="dark">{{ svc.ok ? '正常' : '异常' }}</el-tag>
              </div>
            </div>
            <el-divider style="margin:12px 0" />
            <div style="font-size:12px;color:#8c8c8c;line-height:1.8" v-html="svc.detail" />
          </el-card>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>
<script setup>
import { ref, computed, onMounted, onUnmounted, onActivated, onDeactivated } from 'vue'; import { getMetrics, getMetricsHistory } from '@/api/admin'
const m = ref({})
const services = computed(() => [
  { name:'ollama', label:'🤖 Ollama', ok:!!m.value.ollama?.available, detail: `模型: ${m.value.ollama?.parameter_size||m.value.ollama?.model||'?'}<br>响应: ${m.value.ollama?.avg_response_time||0}s (平均)<br>调用: ${m.value.ollama?.recent_calls||0} 次` },
  { name:'redis', label:'📦 Redis', ok:!!m.value.redis?.available, detail: `版本: ${m.value.redis?.version||'?'}<br>内存: ${m.value.redis?.used_memory_mb||0}MB<br>连接: ${m.value.redis?.connected_clients||0} | 命中: ${m.value.redis?.hit_rate||0}%` },
  { name:'minio', label:'🗄️ MinIO', ok:!!m.value.minio?.available, detail: `Bucket: ${m.value.minio?.bucket||'?'}<br>对象: ${m.value.minio?.object_count||0}<br>大小: ${m.value.minio?.total_size_mb||0}MB` },
  { name:'docker', label:'🐳 Docker', ok:!!m.value.docker?.available, detail: (m.value.docker?.containers||[]).map(c=>`${c.name}: ${c.status==='running'?'✅':'❌'}`).join('<br>')||'无数据' },
  { name:'backend', label:'⚙️ 后端API', ok:m.value.system?.cpu_percent !== undefined, detail: `CPU: ${m.value.system?.cpu_percent||0}%<br>内存: ${m.value.system?.memory?.percent||0}%` },
])
const load = async () => { try { const r = await getMetrics(); m.value = r.data } catch (e) { console.error(e) } }
let t
const startPolling = () => { if (!t) t = setInterval(load, 10000) }
const stopPolling = () => { if (t) { clearInterval(t); t = null } }
onMounted(() => { load(); startPolling() })
onActivated(() => { load(); startPolling() })
onDeactivated(() => { stopPolling() })
onUnmounted(() => { stopPolling() })
</script>
<style scoped>
.status-dot{width:12px;height:12px;border-radius:50%;flex-shrink:0}.dot-ok{background:#10b981;box-shadow:0 0 6px #10b981}.dot-err{background:#ef4444;box-shadow:0 0 6px #ef4444}
</style>
