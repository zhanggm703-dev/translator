<!-- Organization: zhanggaoming -->
<template>
  <div class="admin-terms">
    <div class="page-header" style="margin-bottom:12px">
      <div style="display:flex;gap:8px">
        <el-input v-model="searchText" placeholder="搜索术语..." style="width:200px" clearable @clear="loadTerms" @keyup.enter="loadTerms">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="filterLang" placeholder="目标语言" style="width:120px" clearable @change="loadTerms">
          <el-option v-for="l in langs" :key="l" :label="l" :value="l" />
        </el-select>
        <el-button type="primary" @click="showAddDialog">添加术语</el-button>
        <el-button @click="showImportDialog">批量导入</el-button>
      </div>
    </div>

    <!-- TM 统计 -->
    <el-card style="margin-top:12px" shadow="never">
      <template #header><span>翻译记忆统计</span></template>
      <el-row :gutter="20">
        <el-col :span="6"><div class="stat-card"><span class="stat-num">{{ stats.term_count }}</span><span class="stat-label">术语数</span></div></el-col>
        <el-col :span="6"><div class="stat-card"><span class="stat-num">{{ stats.memory_count }}</span><span class="stat-label">记忆条目</span></div></el-col>
        <el-col :span="6"><div class="stat-card"><span class="stat-num">{{ stats.memory_hit_rate }}%</span><span class="stat-label">命中率</span></div></el-col>
        <el-col :span="6"><div class="stat-card"><span class="stat-num">{{ stats.memory_hits }}/{{ stats.memory_queries }}</span><span class="stat-label">命中/查询</span></div></el-col>
      </el-row>
    </el-card>

    <el-table :data="terms" stripe v-loading="loading" style="margin-top:12px">
      <el-table-column prop="source_term" label="源术语" min-width="150" />
      <el-table-column prop="target_term" label="目标术语" min-width="150" />
      <el-table-column prop="target_lang" label="目标语言" width="90" />
      <el-table-column label="分类" width="90">
        <template #default="{row}">
          <el-tag v-if="row.category==='llm-calibrated'" type="warning" size="small" effect="plain">AI校准</el-tag>
          <span v-else>{{ row.category }}</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="70">
        <template #default="{row}">
          <el-tag :type="row.enabled ? 'success' : 'info'" size="small">{{ row.enabled ? '启用' : '禁用' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="校验" width="100">
        <template #default="{row}">
          <el-tooltip v-if="row.review_status==='suspect'" :content="row.review_note || 'AI 判定译法可疑'" placement="top">
            <el-tag type="danger" size="small">可疑</el-tag>
          </el-tooltip>
          <el-tooltip v-else-if="row.review_status==='ok'" content="AI 校验通过" placement="top">
            <el-tag type="success" size="small">通过</el-tag>
          </el-tooltip>
          <span v-else style="color:var(--text-muted);font-size:12px">未校验</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="140" fixed="right">
        <template #default="{row}">
          <el-button size="small" @click="editTerm(row)">编辑</el-button>
          <el-button size="small" type="danger" @click="deleteTerm(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      style="margin-top:16px;justify-content:center"
      :current-page="page"
      :page-size="pageSize"
      :page-sizes="[10, 20, 50]"
      :total="total"
      layout="total, sizes, prev, pager, next"
      @current-change="p=>{page=p;loadTerms()}"
      @size-change="s=>{pageSize=s;page=1;loadTerms()}"
    />

    <!-- 添加/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="editing ? '编辑术语' : '添加术语'" width="480px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="源术语"><el-input v-model="form.source_term" /></el-form-item>
        <el-form-item label="目标术语"><el-input v-model="form.target_term" /></el-form-item>
        <el-form-item label="源语言">
          <el-select v-model="form.source_lang" style="width:100%">
            <el-option v-for="l in langs" :key="l" :label="l" :value="l" />
            <el-option label="auto" value="auto" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标语言">
          <el-select v-model="form.target_lang" style="width:100%">
            <el-option v-for="l in langs" :key="l" :label="l" :value="l" />
          </el-select>
        </el-form-item>
        <el-form-item label="分类"><el-input v-model="form.category" placeholder="如: ISO, 法律, 医学" /></el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.enabled" active-text="启用" inactive-text="禁用" />
        </el-form-item>
        <el-form-item label="大小写敏感">
          <el-switch v-model="form.case_sensitive" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible=false">取消</el-button>
        <el-button type="primary" @click="saveTerm" :loading="saving">保存</el-button>
      </template>
    </el-dialog>

    <!-- 批量导入对话框 -->
    <el-dialog v-model="importVisible" title="批量导入术语" width="560px">
      <el-tabs v-model="importTab">
        <el-tab-pane label="文本导入" name="text">
          <p style="color:var(--text-muted);margin-bottom:8px">每行一条: 源术语,目标术语,目标语言,分类（逗号分隔）</p>
          <el-input v-model="importText" type="textarea" :rows="10" placeholder="例:&#10;绿色建筑,グリーンビルディング,Japanese,ISO&#10;风险评估,リスク評価,Japanese,ISO" />
        </el-tab-pane>
        <el-tab-pane label="Excel 导入" name="excel">
          <p style="color:var(--text-muted);margin-bottom:8px">选择 .xlsx 文件导入（第一行为表头: 源术语 | 目标术语 | 目标语言 | 分类）</p>
          <el-upload
            :auto-upload="false"
            :limit="1"
            accept=".xlsx"
            :on-change="onExcelChange"
            :file-list="excelFiles"
          >
            <el-button type="primary">选择 Excel 文件</el-button>
          </el-upload>
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="downloadTemplate" type="success" plain>下载模板</el-button>
        <el-button @click="importVisible=false">取消</el-button>
        <el-button type="primary" @click="doImport" :loading="importing">
          {{ importTab === 'excel' ? '导入 Excel' : '导入' }}
        </el-button>
      </template>
    </el-dialog>

  </div>
</template>

<script>
import { Search } from '@element-plus/icons-vue'
import client from '@/api/client'

export default {
  name: 'AdminTerms',
  components: { Search },
  data() {
    return {
      terms: [], total: 0, page: 1, pageSize: 20, loading: false,
      searchText: '', filterLang: '',
      langs: ['Chinese','Japanese','English','Korean','French','German'],
      dialogVisible: false, editing: null, saving: false,
      form: { source_term:'', target_term:'', source_lang:'auto', target_lang:'Chinese', category:'', enabled:true, case_sensitive:false },
      importVisible: false, importText: '', importing: false, importTab: 'text', excelFiles: [],
      stats: { term_count:0, memory_count:0, memory_hit_rate:0, memory_hits:0, memory_queries:0 },
    }
  },
  created() { this.loadTerms(); this.loadStats() },
  methods: {
    async loadTerms() {
      this.loading = true
      try {
        const params = { skip: (this.page-1)*this.pageSize, limit: this.pageSize }
        if (this.searchText) params.search = this.searchText
        if (this.filterLang) params.target_lang = this.filterLang
        const r = await client.get('/api/terms', { params })
        this.terms = r.data.items; this.total = r.data.total
      } finally { this.loading = false }
    },
    async loadStats() {
      try {
        const r = await client.get('/api/tm/stats')
        this.stats = r.data
      } catch(e) {}
    },
    showAddDialog() {
      this.editing = null
      this.form = { source_term:'', target_term:'', source_lang:'auto', target_lang:'Chinese', category:'', enabled:true, case_sensitive:false }
      this.dialogVisible = true
    },
    editTerm(row) {
      this.editing = row.id
      this.form = { ...row }
      this.dialogVisible = true
    },
    async saveTerm() {
      if (!this.form.source_term || !this.form.target_term) return
      this.saving = true
      try {
        if (this.editing) {
          await client.put(`/api/terms/${this.editing}`, this.form)
        } else {
          await client.post('/api/terms', this.form)
        }
        this.dialogVisible = false
        this.loadTerms(); this.loadStats()
      } finally { this.saving = false }
    },
    async deleteTerm(row) {
      try {
        await this.$confirm(`删除术语 "${row.source_term}"?`, '确认', { type: 'warning' })
        await client.delete(`/api/terms/${row.id}`)
        this.loadTerms(); this.loadStats()
      } catch(e) {}
    },
    showImportDialog() { this.importText = ''; this.importTab = 'text'; this.excelFiles = []; this.importVisible = true },
    onExcelChange(file) { this.excelFiles = [file] },
    downloadTemplate() { window.open('/api/terms/template', '_blank') },
    async doImport() {
      if (this.importTab === 'excel') {
        if (!this.excelFiles.length) return
        this.importing = true
        try {
          const formData = new FormData()
          formData.append('file', this.excelFiles[0].raw)
          const r = await client.post('/api/terms/batch-excel', formData)
          this.$message.success(`导入完成: ${r.data.added} 新增, ${r.data.skipped} 跳过`)
          this.importVisible = false
          this.loadTerms(); this.loadStats()
        } finally { this.importing = false }
        return
      }
      if (!this.importText.trim()) return
      this.importing = true
      try {
        const lines = this.importText.trim().split('\n').filter(l=>l.trim())
        const items = lines.map(line => {
          const parts = line.split(',').map(s=>s.trim())
          return {
            source_term: parts[0]||'',
            target_term: parts[1]||'',
            target_lang: parts[2]||'Chinese',
            category: parts[3]||'',
          }
        })
        const r = await client.post('/api/terms/batch', { items })
        this.$message.success(`导入完成: ${r.data.added} 新增, ${r.data.skipped} 跳过`)
        this.importVisible = false
        this.loadTerms(); this.loadStats()
      } finally { this.importing = false }
    },
  },
}
</script>

<style scoped>
.admin-terms { padding: 0 }
.page-header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px }
.page-header h2 { margin: 0 }
.stat-card { text-align: center; padding: 12px }
.stat-num { display: block; font-size: 28px; font-weight: 700; color: var(--brand-color, #409EFF) }
.stat-label { display: block; font-size: 12px; color: var(--text-muted); margin-top: 4px }
</style>
