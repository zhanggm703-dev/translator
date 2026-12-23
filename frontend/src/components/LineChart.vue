<!-- Organization: zhanggaoming -->
<template>
  <div class="chart-container" @mousemove="onMove" @mouseleave="onLeave" ref="chartRef">
    <svg :viewBox="`0 0 ${viewW} ${props.height}`" preserveAspectRatio="xMidYMid meet" class="line-chart">
      <!-- 网格 -->
      <line v-for="i in 4" :key="'g'+i" :x1="0" :y1="i*plotH/4+pad" :x2="viewW" :y2="i*plotH/4+pad"
        stroke="#f0f0f0" stroke-width="1" stroke-dasharray="4,4" />
      <!-- 填充区域 -->
      <polygon v-if="points.length>1" :points="areaPoints" :fill="color" opacity="0.08" />
      <!-- 曲线 -->
      <polyline v-if="points.length>1" :points="linePoints" fill="none"
        :stroke="color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
      <!-- Y轴刻度 -->
      <text v-for="i in 3" :key="'y'+i" :x="viewW-4" :y="pad + plotH - i*plotH/3 + 4"
        font-size="12" fill="#6b7280" text-anchor="end">
        {{ yLabel(maxVal * i / 3) }}
      </text>
      <!-- X轴时间标签 -->
      <text v-for="(label, i) in xLabels" :key="'t'+i"
        :x="4 + i * (viewW-8) / Math.max(xLabels.length-1, 1)"
        :y="props.height - 2" font-size="12" fill="#6b7280" text-anchor="middle">
        {{ label }}
      </text>
      <!-- 标签 -->
      <text :x="6" :y="14" font-size="12" :fill="color" font-weight="600">{{ label }}</text>
      <text :x="viewW-4" :y="14" font-size="12" fill="#666" text-anchor="end">{{ currentDisplay }}</text>
      <!-- 竖线指示器 -->
      <line v-if="hoverIdx>=0" :x1="points[hoverIdx]?.x" :y1="pad" :x2="points[hoverIdx]?.x" :y2="pad+plotH"
        stroke="#ccc" stroke-width="1" stroke-dasharray="3,3" />
      <!-- 悬浮点 -->
      <circle v-if="hoverIdx>=0" :cx="points[hoverIdx]?.x" :cy="points[hoverIdx]?.y"
        r="5" :fill="color" stroke="#fff" stroke-width="2" />
    </svg>
    <!-- 悬浮提示 -->
    <div v-if="hoverIdx>=0 && hoverData" class="chart-tooltip" :style="tooltipStyle">
      <div>{{ hoverData.time }}</div>
      <div style="font-weight:700;color:#262626">{{ hoverData.value }}</div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, reactive, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  data: { type: Array, default: () => [] },
  timeLabels: { type: Array, default: () => [] },
  width: { type: Number, default: 400 },
  height: { type: Number, default: 140 },
  color: { type: String, default: '#409eff' },
  label: { type: String, default: '' },
  maxValue: { type: Number, default: 100 },
  suffix: { type: String, default: '' },
  autoBandwidth: { type: Boolean, default: false },
})

const chartRef = ref(null)
const hoverIdx = ref(-1)
const hoverData = ref(null)
const tooltipStyle = reactive({})

// viewBox 宽度取容器实际宽度和 props.width 的较大值，保证曲线不会太挤
const containerWidth = ref(400)
let observer = null
onMounted(() => {
  if (chartRef.value) {
    containerWidth.value = chartRef.value.getBoundingClientRect().width || 400
    observer = new ResizeObserver(() => {
      if (chartRef.value) {
        containerWidth.value = chartRef.value.getBoundingClientRect().width || 400
      }
    })
    observer.observe(chartRef.value)
  }
})
onUnmounted(() => { if (observer) observer.disconnect() })

// viewBox 宽度：至少等于容器宽（CSS缩放时自动填充），但画曲线时用固定坐标
const viewW = computed(() => Math.max(containerWidth.value, props.width))

const pad = 18
const plotH = computed(() => props.height - pad * 2 - 16)

const maxVal = computed(() => Math.max(props.maxValue, ...props.data, 1))

const points = computed(() => {
  if (!props.data.length) return []
  const w = viewW.value
  const step = props.data.length > 1 ? (w - 8) / (props.data.length - 1) : w
  return props.data.map((v, i) => ({
    x: 4 + i * step,
    y: pad + plotH.value - (v / maxVal.value) * plotH.value,
    value: v,
  }))
})

const xLabels = computed(() => {
  if (props.timeLabels.length) {
    if (props.timeLabels.length <= 5) return props.timeLabels
    const step = Math.floor(props.timeLabels.length / 4)
    return props.timeLabels.filter((_, i) => i % step === 0 || i === props.timeLabels.length - 1)
  }
  return []
})

const linePoints = computed(() => points.value.map(p => `${p.x},${p.y}`).join(' '))
const areaPoints = computed(() => {
  if (!points.value.length) return ''
  const f = points.value[0], l = points.value[points.value.length - 1]
  return `${f.x},${pad + plotH.value} ${linePoints.value} ${l.x},${pad + plotH.value}`
})

const currentDisplay = computed(() => {
  const v = props.data[props.data.length - 1]
  return v !== undefined ? formatValue(v) : ''
})

const formatValue = (v) => {
  if (props.autoBandwidth) return formatBandwidth(v)
  return `${v}${props.suffix}`
}

const yLabel = (v) => {
  if (props.autoBandwidth) return formatBandwidth(v)
  return `${Math.round(v)}${props.suffix}`
}

const formatBandwidth = (v) => {
  if (!v) return '0 B/s'
  if (v >= 1048576) return (v / 1048576).toFixed(1) + ' MB/s'
  if (v >= 1024) return (v / 1024).toFixed(1) + ' KB/s'
  return v.toFixed(0) + ' B/s'
}

const onMove = (e) => {
  if (!points.value.length) return
  const rect = chartRef.value.getBoundingClientRect()
  const scaleX = viewW.value / rect.width  // SVG坐标系 → CSS像素 转换
  const mx = (e.clientX - rect.left) * scaleX
  let closest = 0, minDist = Infinity
  points.value.forEach((p, i) => {
    const d = Math.abs(p.x - mx)
    if (d < minDist) { minDist = d; closest = i }
  })
  if (minDist > 30) { hoverIdx.value = -1; hoverData.value = null; return }
  hoverIdx.value = closest
  const p = points.value[closest]
  const timeLabel = props.timeLabels[closest] || ''
  hoverData.value = { time: timeLabel, value: formatValue(p.value) }
  // 提示框位置用 CSS 像素
  const tx = Math.min(p.x / scaleX + 10, rect.width - 120)
  const ty = p.y / scaleX - 40
  tooltipStyle.left = tx + 'px'
  tooltipStyle.top = ty + 'px'
}

const onLeave = () => { hoverIdx.value = -1; hoverData.value = null }
</script>

<style scoped>
.chart-container { position: relative; width: 100% }
.line-chart { display: block; width: 100%; height: auto; overflow: visible }
.chart-tooltip {
  position: absolute; background: #fff; border: 1px solid #e8e8e8;
  border-radius: 4px; padding: 6px 10px; font-size: 12px; color: #8c8c8c;
  box-shadow: 0 2px 8px rgba(0,0,0,0.1); pointer-events: none; z-index: 10;
  white-space: nowrap;
}
</style>
