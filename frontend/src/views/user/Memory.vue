<!-- Organization: zhanggaoming -->
<template>
  <div class="memory-page">
    <section class="memory-header">
      <div>
        <p>管理常用翻译片段，提升重复内容的翻译一致性</p>
      </div>
      <el-button type="primary" @click="openCreate">新增记忆</el-button>
    </section>

    <section class="memory-toolbar">
      <div class="toolbar-search">
        <el-input v-model="searchText" placeholder="搜索源文本或目标文本" clearable @input="debouncedSearch" />
        <el-select v-model="filterLang" placeholder="全部语言对" clearable>
        <el-option label="全部" value="" />
        <el-option v-for="pair in languagePairs" :key="pair.value" :label="pair.label" :value="pair.value" />
        </el-select>
      </div>
      <div class="toolbar-actions">
        <span v-if="selectedIds.length" class="selection-hint">已选择 {{ selectedIds.length }} 条</span>
        <el-button type="danger" plain @click="batchDelete" :disabled="selectedIds.length===0">批量删除</el-button>
        <el-button type="warning" plain @click="cleanCorrupted">清理无效记忆</el-button>
        <el-button type="danger" plain @click="clearAll">清空全部</el-button>
      </div>
    </section>

    <section class="memory-table-card">
      <div class="table-summary">
        <span>记忆条目</span><strong>{{ displayTotal }}</strong><span class="summary-muted">条</span>
      </div>
    <el-table :data="memories" v-loading="loading" class="memory-table" stripe empty-text="暂无翻译记忆" @selection-change="onSelectionChange">
      <el-table-column type="selection" width="52" />
      <el-table-column prop="source_lang" label="源语言" width="100" />
      <el-table-column prop="target_lang" label="目标语言" width="100" />
      <el-table-column prop="source_text" label="源文本" show-overflow-tooltip />
      <el-table-column prop="target_text" label="目标文本" show-overflow-tooltip />
      <el-table-column prop="usage_count" label="使用次数" width="100" align="center" />
      <el-table-column label="操作" width="180" fixed="right">
        <template #default="{ row }">
          <el-button size="small" @click="edit(row)">编辑</el-button>
          <el-button size="small" type="danger" @click="removeConfirm(row.id)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="memory-pagination" v-if="displayTotal > 0">
      <el-pagination v-model:current-page="currentPage" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="displayTotal" layout="total, sizes, prev, pager, next" @size-change="fetchMemories" @current-change="fetchMemories" />
    </div>
    </section>

    <el-dialog v-model="dialogVisible" :title="isEdit?'编辑记忆':'新增记忆'" width="600px" @closed="resetForm">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
        <el-form-item label="源语言" prop="source_lang">
          <el-select v-model="form.source_lang" style="width:100%">
            <el-option v-for="lang in LANGUAGE_OPTIONS" :key="lang.value" :label="lang.label" :value="lang.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标语言" prop="target_lang">
          <el-select v-model="form.target_lang" style="width:100%">
            <el-option v-for="lang in LANGUAGE_OPTIONS" :key="lang.value" :label="lang.label" :value="lang.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="源文本" prop="source_text"><el-input type="textarea" v-model="form.source_text" :rows="4" placeholder="请输入源文本" /></el-form-item>
        <el-form-item label="目标文本" prop="target_text"><el-input type="textarea" v-model="form.target_text" :rows="4" placeholder="请输入目标文本" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>

</template>

<script>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import client from '@/api/client'
import { getMemories, createMemory, updateMemory, deleteMemory } from '@/api/memory'
import { ElMessage, ElMessageBox } from 'element-plus'

const LANGUAGE_OPTIONS = [
  { label: '自动检测', value: 'auto' },
  { label: '中文', value: 'Chinese' },
  { label: '英文', value: 'English' },
  { label: '日文', value: 'Japanese' },
]

export default {
  name: 'Memory',

  setup() {

    const memories = ref([])
    const loading = ref(false)
    const saving = ref(false)
    const dialogVisible = ref(false)
    const isEdit = ref(false)
    const formRef = ref(null)
    const searchText = ref('')
    const filterLang = ref('')
    const currentPage = ref(1)
    const pageSize = ref(20)
    const total = ref(0)
    const form = ref(getDefaultForm())

    const rules = {
      source_lang: [{ required: true, message: '请选择源语言', trigger: 'change' }],
      target_lang: [{ required: true, message: '请选择目标语言', trigger: 'change' }],
      source_text: [{ required: true, message: '请输入源文本', trigger: 'blur' }, { min: 1, max: 10000, message: '长度在 1 到 10000 字符', trigger: 'blur' }],
      target_text: [{ required: true, message: '请输入目标文本', trigger: 'blur' }, { min: 1, max: 10000, message: '长度在 1 到 10000 字符', trigger: 'blur' }],
    }

    const languagePairs = computed(() => {
      const pairs = new Set()
      memories.value.forEach(m => pairs.add(`${m.source_lang} → ${m.target_lang}`))
      return Array.from(pairs).map(p => ({ label: p, value: p }))
    })

    const displayTotal = computed(() => total.value)

    const delayedSearchText = ref('')
    let debounceTimer = null
    const debouncedSearch = () => {
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(() => { delayedSearchText.value = searchText.value }, 300)
    }

    watch([delayedSearchText, filterLang], () => { currentPage.value = 1; fetchMemories() })

    function getDefaultForm() { return { source_lang:'auto', target_lang:'Chinese', source_text:'', target_text:'' } }
    function getErrorMessage(err) { return err.response?.data?.detail || err.message || '未知错误' }

    const fetchMemories = async () => {
      loading.value = true
      try {
        const params = { skip: (currentPage.value-1)*pageSize.value, limit: pageSize.value }
        if (searchText.value) params.search = searchText.value
        if (filterLang.value) params.target_lang = filterLang.value.split(' → ')[1] || filterLang.value
        const res = await getMemories(params)
        memories.value = res.data.items || []
        total.value = res.data.total || 0
        selectedIds.value = []
        if (!memories.value.length && currentPage.value > 1 && total.value > 0) {
          currentPage.value -= 1
          await fetchMemories()
        }
      } catch (err) { ElMessage.error(`获取记忆列表失败: ${getErrorMessage(err)}`) }
      finally { loading.value = false }
    }

    const openCreate = () => { isEdit.value = false; form.value = getDefaultForm(); dialogVisible.value = true }
    const edit = (row) => { isEdit.value = true; form.value = { ...row, _id: row.id }; dialogVisible.value = true }
    const resetForm = () => { form.value = getDefaultForm(); isEdit.value = false; formRef.value?.clearValidate(); formRef.value?.resetFields() }

    const save = async () => {
      try { await formRef.value.validate() } catch { return }
      saving.value = true
      try {
        const payload = { source_lang: form.value.source_lang, target_lang: form.value.target_lang, source_text: form.value.source_text, target_text: form.value.target_text }
        if (isEdit.value && form.value._id) await updateMemory(form.value._id, payload)
        else await createMemory(payload)
        ElMessage.success('保存成功')
        dialogVisible.value = false
        fetchMemories()
      } catch (err) { ElMessage.error(`保存失败: ${getErrorMessage(err)}`) }
      finally { saving.value = false }
    }

    const removeConfirm = async (id) => {
      try { await ElMessageBox.confirm('确定删除这条记忆吗？', '确认删除', { confirmButtonText:'删除', cancelButtonText:'取消', type:'warning' }) }
      catch { return }
      try { await deleteMemory(id); ElMessage.success('删除成功'); fetchMemories() }
      catch (err) { ElMessage.error(`删除失败: ${getErrorMessage(err)}`) }
    }

    const selectedIds = ref([])
    const onSelectionChange = (rows) => { selectedIds.value = rows.map(r => r.id) }

    const batchDelete = async () => {
      if (!selectedIds.value.length) return
      try { await ElMessageBox.confirm(`确定删除选中的 ${selectedIds.value.length} 条记忆？`, '批量删除', { confirmButtonText:'删除', cancelButtonText:'取消', type:'warning' }) }
      catch { return }
      try { await client.post('/api/memory/batch-delete', { ids: selectedIds.value }); ElMessage.success(`已删除 ${selectedIds.value.length} 条`); selectedIds.value = []; fetchMemories() }
      catch (err) { ElMessage.error(`删除失败: ${getErrorMessage(err)}`) }
    }

    const clearAll = async () => {
      try { await ElMessageBox.confirm('确定清空全部翻译记忆？', '清空确认', { confirmButtonText:'清空', cancelButtonText:'取消', type:'error' }) }
      catch { return }
      try { const res = await client.delete('/api/memory'); ElMessage.success(`已清空 ${res.data.deleted} 条记忆`); fetchMemories() }
      catch (err) { ElMessage.error(`清空失败: ${getErrorMessage(err)}`) }
    }

    const cleanCorrupted = async () => {
      try { await ElMessageBox.confirm('确定清理含无效标记的记忆？', '清理', { confirmButtonText:'清理', cancelButtonText:'取消', type:'warning' }) }
      catch { return }
      try { const res = await client.post('/api/memory/clean'); ElMessage.success(`已清理 ${res.data.cleaned} 条无效记忆`); fetchMemories() }
      catch (err) { ElMessage.error(`清理失败: ${getErrorMessage(err)}`) }
    }

    onMounted(fetchMemories)
    onUnmounted(() => { clearTimeout(debounceTimer) })

    return {
      memories, loading, saving, dialogVisible, isEdit, formRef, form, rules,
      searchText, filterLang, languagePairs, debouncedSearch,
      currentPage, pageSize, total, displayTotal,
      LANGUAGE_OPTIONS,
      fetchMemories, openCreate, edit, save, resetForm, removeConfirm,
      selectedIds, onSelectionChange, batchDelete, clearAll, cleanCorrupted,
    }
  },
}
</script>

<style scoped>
.memory-page { display: flex; flex-direction: column; gap: 16px; max-width: 1500px; margin: 0 auto; }
.memory-header { display: flex; align-items: center; justify-content: space-between; gap: 20px; }
.memory-header h3 { margin: 0; color: #1f3553; font-size: 24px; font-weight: 600; }
.memory-header p { margin: 8px 0 0; color: #8693a6; font-size: 13px; }
.memory-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 16px 20px; background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; box-shadow: 0 2px 8px rgba(31, 56, 88, 0.04); }
.toolbar-search, .toolbar-actions { display: flex; align-items: center; gap: 10px; }
.toolbar-search .el-input { width: 280px; }
.toolbar-search .el-select { width: 190px; }
.toolbar-actions { justify-content: flex-end; flex-wrap: wrap; }
.selection-hint { color: #409eff; font-size: 13px; white-space: nowrap; }
.memory-table-card { overflow: hidden; background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; box-shadow: 0 2px 8px rgba(31, 56, 88, 0.04); }
.table-summary { display: flex; align-items: baseline; gap: 6px; padding: 18px 20px 14px; color: #526277; font-size: 15px; font-weight: 600; }
.table-summary strong { color: #1f3553; font-size: 18px; }
.summary-muted { color: #9aa6b5; font-size: 13px; font-weight: 400; }
.memory-table :deep(.el-table__header th) { height: 46px; color: #526277; background: #f7f9fc; font-weight: 600; }
.memory-table :deep(.el-table__row td) { padding: 13px 0; }
.memory-table :deep(.cell) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.memory-table :deep(.el-table__empty-block) { min-height: 130px; }
.memory-pagination { display: flex; justify-content: flex-end; padding: 16px 20px 18px; border-top: 1px solid #eef2f7; }

@media (max-width: 900px) {
  .memory-toolbar { align-items: stretch; flex-direction: column; }
  .toolbar-search { flex-wrap: wrap; }
  .toolbar-search .el-input { flex: 1; min-width: 220px; }
  .toolbar-search .el-select { flex: 1; min-width: 180px; }
  .toolbar-actions { justify-content: flex-start; }
}

@media (max-width: 600px) {
  .memory-header { align-items: flex-start; flex-direction: column; }
  .toolbar-search, .toolbar-actions { align-items: stretch; flex-direction: column; }
  .toolbar-search .el-input, .toolbar-search .el-select { width: 100%; min-width: 0; }
  .toolbar-actions .el-button { width: 100%; margin-left: 0; }
  .memory-pagination { justify-content: center; overflow-x: auto; }
}
</style>
