<!-- Organization: zhanggaoming -->
<template>
  <div>
    <div class="terms-toolbar">
      <el-input v-model="searchText" placeholder="搜索术语" clearable style="width:300px"/>
      <el-select v-model="filterLang" placeholder="语言对" clearable style="width:200px;margin-left:12px">
        <el-option label="全部" value=""/>
        <el-option v-for="pair in languagePairs" :key="pair.value" :label="pair.label" :value="pair.value"/>
      </el-select>
      <el-button type="primary" style="margin-left:auto" @click="openCreate">新增术语</el-button>
      <el-button style="margin-left:8px" @click="showImport">批量导入</el-button>
      <el-button style="margin-left:8px" @click="downloadTemplate">下载模板</el-button>
      <el-upload :auto-upload="false" :show-file-list="false" accept=".xlsx" :on-change="onQuickExcel" style="display:inline-block;margin-left:8px">
        <el-button>导入 Excel</el-button>
      </el-upload>
    </div>

    <el-table :data="filteredTerms" v-loading="loading" style="margin-top:16px" stripe>
      <el-table-column prop="source_lang" label="源语言" width="100"/>
      <el-table-column prop="target_lang" label="目标语言" width="100"/>
      <el-table-column prop="source_term" label="源术语" show-overflow-tooltip/>
      <el-table-column prop="target_term" label="目标术语" show-overflow-tooltip/>
      <el-table-column label="操作" width="140" fixed="right">
        <template #default="{row}">
          <el-button size="small" @click="edit(row)">编辑</el-button>
          <el-button size="small" type="danger" @click="removeConfirm(row.id)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="terms-pagination">
      <el-pagination v-model:current-page="currentPage" v-model:page-size="pageSize"
        :page-sizes="[20,50,100]" :total="displayTotal" layout="total,sizes,prev,pager,next"
        @size-change="fetchTerms" @current-change="fetchTerms"/>
    </div>

    <el-dialog v-model="dialogVisible" :title="isEdit?'编辑术语':'新增术语'" width="550px" @closed="resetForm">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="源语言" prop="source_lang">
          <el-select v-model="form.source_lang" style="width:100%">
            <el-option v-for="lang in LANGUAGE_OPTIONS" :key="lang.value" :label="lang.label" :value="lang.value"/>
          </el-select>
        </el-form-item>
        <el-form-item label="目标语言" prop="target_lang">
          <el-select v-model="form.target_lang" style="width:100%">
            <el-option v-for="lang in LANGUAGE_OPTIONS" :key="lang.value" :label="lang.label" :value="lang.value"/>
          </el-select>
        </el-form-item>
        <el-form-item label="源术语" prop="source_term">
          <el-input v-model="form.source_term" placeholder="例如：API、机器学习、GPU"/>
        </el-form-item>
        <el-form-item label="目标术语" prop="target_term">
          <el-input v-model="form.target_term" placeholder="例如：应用程序接口、機械学習、图形处理器"/>
        </el-form-item>
        <el-form-item label="大小写敏感">
          <el-switch v-model="form.case_sensitive"/>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importVisible" title="批量导入术语" width="560px">
      <el-tabs v-model="importTab">
        <el-tab-pane label="文本导入" name="text">
          <p style="color:var(--text-muted);margin-bottom:8px">每行一条: 源术语,目标术语,目标语言,分类</p>
          <el-input v-model="importText" type="textarea" :rows="10"/>
        </el-tab-pane>
        <el-tab-pane label="Excel 导入" name="excel">
          <p style="color:var(--text-muted);margin-bottom:8px">选择 .xlsx 文件（表头: 源术语|目标术语|目标语言|分类）</p>
          <el-upload :auto-upload="false" :limit="1" accept=".xlsx" :on-change="onExcelChange" :file-list="excelFiles">
            <el-button type="primary">选择 Excel 文件</el-button>
          </el-upload>
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="importVisible=false">取消</el-button>
        <el-button type="primary" @click="doImport" :loading="importing">{{ importTab==='excel'?'导入 Excel':'导入' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import { ref, computed, onMounted, watch } from 'vue'
import { getTerms, createTerm, updateTerm, deleteTerm } from '@/api/memory'
import client from '@/api/client'
import { ElMessage, ElMessageBox } from 'element-plus'

const LANGUAGE_OPTIONS = [
  { label: '中文', value: 'Chinese' },
  { label: '英文', value: 'English' },
  { label: '日文', value: 'Japanese' },
]

export default {
  name: 'Terms',
  setup() {
    const terms = ref([])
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
      target_lang: [{ required: true, message: '请选择目标语言', trigger: 'change' },
        { validator: (rule, value, callback) => { if (value === form.value.source_lang) callback(new Error('源语言和目标语言不能相同')); else callback() }, trigger: 'change' }],
      source_term: [{ required: true, message: '请输入源术语', trigger: 'blur' }, { min: 1, max: 500, message: '长度在 1 到 500 字符', trigger: 'blur' }],
      target_term: [{ required: true, message: '请输入目标术语', trigger: 'blur' }, { min: 1, max: 500, message: '长度在 1 到 500 字符', trigger: 'blur' }],
    }

    const filteredTerms = computed(() => {
      let result = terms.value
      if (searchText.value) {
        const kw = searchText.value.toLowerCase()
        result = result.filter(t => (t.source_term&&t.source_term.toLowerCase().includes(kw))||(t.target_term&&t.target_term.toLowerCase().includes(kw)))
      }
      if (filterLang.value) result = result.filter(t => `${t.source_lang}→${t.target_lang}`===filterLang.value)
      return result
    })

    const displayTotal = computed(() => {
      const hasFilter = !!(searchText.value||filterLang.value)
      return hasFilter ? filteredTerms.value.length : total.value
    })

    watch([searchText, filterLang], () => { currentPage.value = 1 })

    const languagePairs = computed(() => {
      const pairs = new Set()
      terms.value.forEach(t => pairs.add(`${t.source_lang}→${t.target_lang}`))
      return Array.from(pairs).map(p=>({label:p, value:p}))
    })

    function getDefaultForm() { return { source_lang:'Chinese', target_lang:'English', source_term:'', target_term:'', case_sensitive:false } }
    function getErrorMessage(err) { return err.response?.data?.detail || err.message || '未知错误' }

    const fetchTerms = async () => {
      loading.value = true
      try {
        const res = await getTerms({ params: { skip:(currentPage.value-1)*pageSize.value, limit:pageSize.value }, timeout:10000 })
        if (Array.isArray(res.data)) { terms.value=res.data; total.value=res.data.length }
        else { terms.value=res.data.items||[]; total.value=res.data.total||0 }
      } catch(err) { ElMessage.error(`获取术语列表失败: ${getErrorMessage(err)}`) }
      finally { loading.value = false }
    }

    const openCreate = () => { isEdit.value=false; form.value=getDefaultForm(); dialogVisible.value=true }
    const edit = (row) => { isEdit.value=true; form.value={...row, _id:row.id}; dialogVisible.value=true }
    const resetForm = () => { form.value=getDefaultForm(); isEdit.value=false; formRef.value?.clearValidate(); formRef.value?.resetFields() }

    const save = async () => {
      try { await formRef.value.validate() } catch { return }
      saving.value = true
      try {
        const payload = { source_lang:form.value.source_lang, target_lang:form.value.target_lang, source_term:form.value.source_term.trim(), target_term:form.value.target_term.trim(), case_sensitive:form.value.case_sensitive }
        if (isEdit.value&&form.value._id) await updateTerm(form.value._id, payload)
        else await createTerm(payload)
        ElMessage.success('保存成功')
        dialogVisible.value=false; fetchTerms()
      } catch(err) { ElMessage.error(`保存失败: ${getErrorMessage(err)}`) }
      finally { saving.value = false }
    }

    const remove = async (id) => { try { await deleteTerm(id); ElMessage.success('删除成功'); fetchTerms() } catch(err) { ElMessage.error(`删除失败: ${getErrorMessage(err)}`) } }
    const removeConfirm = async (id) => {
      try { await ElMessageBox.confirm('确定删除这条术语吗？', '确认删除', { confirmButtonText:'删除', cancelButtonText:'取消', type:'warning' }) }
      catch { return }
      await remove(id)
    }

    const importVisible = ref(false)
    const importTab = ref('text')
    const excelFiles = ref([])
    const importText = ref('')
    const importing = ref(false)

    const showImport = () => { importText.value=''; importTab.value='text'; excelFiles.value=[]; importVisible.value=true }
    const onExcelChange = (file) => { excelFiles.value=[file] }

    const doImport = async () => {
      if (importTab.value==='excel') {
        if (!excelFiles.value.length) return
        importing.value=true
        try {
          const fd = new FormData()
          fd.append('file', excelFiles.value[0].raw)
          const r = await client.post('/api/terms/batch-excel', fd)
          ElMessage.success(`导入: ${r.data.added} 新增, ${r.data.skipped} 跳过`)
          importVisible.value=false; fetchTerms()
        } finally { importing.value=false }
        return
      }
      if (!importText.value.trim()) return
      importing.value=true
      try {
        const lines = importText.value.trim().split('\n').filter(l=>l.trim())
        const items = lines.map(l=>{ const p=l.split(','); return { source_term:p[0]||'', target_term:p[1]||'', target_lang:p[2]||'Chinese', category:p[3]||'' } })
        const r = await client.post('/api/terms/batch', { items })
        ElMessage.success(`导入: ${r.data.added} 新增, ${r.data.skipped} 跳过`)
        importVisible.value=false; fetchTerms()
      } finally { importing.value=false }
    }

    const downloadTemplate = () => { window.open('/api/terms/template', '_blank') }

    const onQuickExcel = async (file) => {
      const fd = new FormData()
      fd.append('file', file.raw)
      try {
        const r = await client.post('/api/terms/batch-excel', fd)
        ElMessage.success(`导入: ${r.data.added} 新增, ${r.data.skipped} 跳过`)
        fetchTerms()
      } catch(e) { ElMessage.error('Excel 导入失败') }
    }

    onMounted(fetchTerms)

    return {
      terms,loading,saving,dialogVisible,isEdit,formRef,form,rules,searchText,filterLang,filteredTerms,languagePairs,
      currentPage,pageSize,total,displayTotal,LANGUAGE_OPTIONS,
      fetchTerms,openCreate,edit,save,remove,removeConfirm,
      importVisible,importTab,excelFiles,importText,importing,showImport,onExcelChange,doImport,downloadTemplate,onQuickExcel,
    }
  },
}
</script>

<style scoped>
.terms-toolbar{display:flex;align-items:center}
.terms-pagination{display:flex;justify-content:flex-end;margin-top:16px}
</style>
