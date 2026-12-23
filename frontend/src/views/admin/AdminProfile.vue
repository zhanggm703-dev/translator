<!-- Organization: zhanggaoming -->
<template>
  <el-card class="profile-card">
    <template #header>
      <div class="card-header">
        <span>管理员信息</span>
      </div>
    </template>

    <el-form :model="form" label-width="100px" style="max-width: 500px;">
      <el-form-item label="用户名">
        <el-input v-model="form.username" disabled />
      </el-form-item>
      <el-form-item label="邮箱">
        <el-input v-model="form.email" placeholder="请输入邮箱" />
      </el-form-item>
      <el-form-item label="角色">
        <el-tag type="danger">管理员</el-tag>
      </el-form-item>
      <el-form-item label="状态">
        <el-tag :type="form.status === 'active' ? 'success' : 'danger'">
          {{ form.status === 'active' ? '正常' : '已禁用' }}
        </el-tag>
      </el-form-item>
      <el-form-item label="注册时间">
        <span>{{ form.created_at || '-' }}</span>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="saving" @click="handleSave">保存修改</el-button>
      </el-form-item>
    </el-form>
  </el-card>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getMe, updateProfile } from '@/api/auth'

const saving = ref(false)
const form = reactive({
  username: '',
  email: '',
  role: '',
  status: '',
  created_at: '',
})

const loadProfile = async () => {
  try {
    const res = await getMe()
    Object.assign(form, res.data)
  } catch (err) {
    ElMessage.error('加载个人信息失败')
  }
}

const handleSave = async () => {
  saving.value = true
  try {
    await updateProfile({ email: form.email })
    ElMessage.success('个人信息已更新')
    const user = JSON.parse(sessionStorage.getItem('user') || '{}')
    user.email = form.email
    sessionStorage.setItem('user', JSON.stringify(user))
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

onMounted(loadProfile)
</script>

<style scoped>
.profile-card {
  max-width: 600px;
}

.card-header {
  font-size: 16px;
  font-weight: 600;
}
</style>
