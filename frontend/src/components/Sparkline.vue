<template>
  <svg class="sparkline" viewBox="0 0 120 32" preserveAspectRatio="none" aria-hidden="true">
    <polygon v-if="points.length > 1" :points="areaPoints" :fill="color" opacity="0.12" />
    <polyline v-if="points.length > 1" :points="linePoints" :stroke="color" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  data: { type: Array, default: () => [] },
  color: { type: String, default: '#409eff' },
})

const points = computed(() => {
  const values = props.data.map(Number).filter(Number.isFinite)
  if (!values.length) return []
  const min = Math.min(...values)
  const max = Math.max(...values)
  const range = max - min || 1
  const step = values.length > 1 ? 116 / (values.length - 1) : 116
  return values.map((value, index) => `${2 + index * step},${28 - ((value - min) / range) * 22}`)
})

const linePoints = computed(() => points.value.join(' '))
const areaPoints = computed(() => points.value.length ? `2,30 ${linePoints.value} 118,30` : '')
</script>

<style scoped>
.sparkline { display: block; width: 100%; height: 32px; overflow: visible; }
</style>
