<!-- Organization: zhanggaoming -->
<template>
  <el-dialog
    :model-value="visible"
    title="翻译预览"
    width="800px"
    :close-on-click-modal="false"
    @update:model-value="$emit('close')"
  >
    <div v-loading="loading">
      <el-alert v-if="note" :title="note" type="warning" :closable="false" style="margin-bottom: 12px;" />
      <el-table :data="items" max-height="500" stripe v-if="items.length">
        <el-table-column type="index" width="50" label="#" />
        <el-table-column prop="original" label="原文" min-width="250">
          <template #default="{ row }">
            <div style="white-space: pre-wrap; word-break: break-all;">{{ row.original }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="translated" label="译文" min-width="250">
          <template #default="{ row }">
            <div style="white-space: pre-wrap; word-break: break-all;">{{ row.translated }}</div>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-else-if="!loading" description="暂无预览数据" />
    </div>
  </el-dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import client from '@/api/client'

const props = defineProps({
  taskId: { type: String, required: true },
  visible: { type: Boolean, default: false },
})
defineEmits(['close'])

const items = ref([])
const note = ref('')
const loading = ref(false)

async function fetchPreview() {
  if (!props.taskId) return
  loading.value = true
  try {
    const res = await client.get(`/api/tasks/${props.taskId}/preview`)
    items.value = res.data.items || []
    note.value = res.data.note || ''
  } catch (e) {
    items.value = []
    note.value = e.response?.data?.detail || '获取预览失败'
  } finally {
    loading.value = false
  }
}

watch(() => props.visible, (v) => {
  if (v) fetchPreview()
})
</script>
