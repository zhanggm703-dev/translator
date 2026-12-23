<template>
  <el-card class="performance-card" shadow="hover" :body-style="{ padding: '16px 18px' }">
    <div class="performance-main">
      <div class="performance-icon" :style="{ background: iconBackground }">
        <el-icon :size="25" :color="color"><component :is="icon" /></el-icon>
      </div>
      <div class="performance-content">
        <div class="performance-value">{{ value }}<small>{{ unit }}</small></div>
        <div class="performance-label">{{ label }}</div>
      </div>
    </div>
    <div class="performance-footer">
      <Sparkline :data="data" :color="color" />
      <span v-if="trend" :class="['performance-trend', trendType]">{{ trend }}</span>
    </div>
  </el-card>
</template>

<script setup>
import Sparkline from './Sparkline.vue'

defineProps({
  icon: { type: [Object, Function], required: true },
  iconBackground: { type: String, default: '#eef6ff' },
  color: { type: String, default: '#409eff' },
  value: { type: [String, Number], default: 0 },
  unit: { type: String, default: '' },
  label: { type: String, default: '' },
  data: { type: Array, default: () => [] },
  trend: { type: String, default: '' },
  trendType: { type: String, default: 'neutral' },
})
</script>

<style scoped>
.performance-card { height: 100%; }
.performance-main { display: flex; align-items: center; gap: 13px; min-width: 0; }
.performance-icon { display: flex; align-items: center; justify-content: center; width: 46px; height: 46px; flex: 0 0 46px; border-radius: 12px; }
.performance-content { min-width: 0; }
.performance-value { overflow: hidden; color: #303133; font-size: 27px; font-weight: 700; line-height: 1.08; text-overflow: ellipsis; white-space: nowrap; }
.performance-value small { margin-left: 2px; color: #909399; font-size: 13px; font-weight: 400; }
.performance-label { overflow: hidden; margin-top: 5px; color: #909399; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.performance-footer { display: grid; grid-template-columns: minmax(80px, 1fr) auto; align-items: center; gap: 8px; margin-top: 10px; }
.performance-trend { font-size: 11px; white-space: nowrap; }
.performance-trend.up { color: #f56c6c; }
.performance-trend.down { color: #67c23a; }
.performance-trend.neutral { color: #909399; }
</style>
