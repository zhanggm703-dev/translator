<!-- Organization: zhanggaoming -->
<template>
  <div class="profile-page">
    <!-- ==================== 基本信息 ==================== -->
    <el-card class="section-card">
      <template #header>
        <div class="card-header">基本信息</div>
      </template>

      <el-form :model="profileForm" label-width="100px" style="max-width: 500px;">
        <el-form-item label="用户名">
          <el-input v-model="profileForm.username" disabled />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="profileForm.email" placeholder="请输入邮箱" />
        </el-form-item>
        <el-form-item label="角色">
          <el-tag :type="profileForm.role === 'admin' ? 'danger' : 'info'">
            {{ profileForm.role === 'admin' ? '管理员' : '普通用户' }}
          </el-tag>
        </el-form-item>
        <el-form-item label="状态">
          <el-tag :type="profileForm.status === 'active' ? 'success' : 'danger'">
            {{ profileForm.status === 'active' ? '正常' : '已禁用' }}
          </el-tag>
        </el-form-item>
        <el-form-item label="注册时间">
          <span>{{ profileForm.created_at || '-' }}</span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="savingProfile" @click="handleSaveProfile">
            保存修改
          </el-button>
          <el-button type="warning" @click="showPwdDialog">修改密码</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- ==================== 修改密码弹窗 ==================== -->
    <el-dialog v-model="pwdDialogVisible" title="修改密码" width="460px" :close-on-click-modal="false">
      <el-alert type="info" :closable="false" style="margin-bottom: 16px">
        <template #title>
          <span style="font-size:13px">密码要求：至少 8 位，必须包含大写字母、小写字母和数字</span>
        </template>
      </el-alert>

      <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="80px">
        <el-form-item label="旧密码" prop="old_password">
          <el-input v-model="pwdForm.old_password" type="password" show-password placeholder="请输入旧密码" />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input v-model="pwdForm.new_password" type="password" show-password placeholder="至少8位，含大小写字母和数字" />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirm_password">
          <el-input v-model="pwdForm.confirm_password" type="password" show-password placeholder="请再次输入新密码" />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="pwdDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingPwd" @click="handleChangePwd">确认修改</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getMe, updateProfile, changePassword } from '@/api/auth'

// =========================
// 基本信息
// =========================
const savingProfile = ref(false)
const profileForm = reactive({
  username: '',
  email: '',
  role: '',
  status: '',
  created_at: '',
})

const loadProfile = async () => {
  try {
    const res = await getMe()
    Object.assign(profileForm, res.data)
  } catch (err) {
    ElMessage.error('加载个人信息失败')
  }
}

const handleSaveProfile = async () => {
  savingProfile.value = true
  try {
    await updateProfile({ email: profileForm.email })
    ElMessage.success('个人信息已更新')
    const user = JSON.parse(sessionStorage.getItem('user') || '{}')
    user.email = profileForm.email
    sessionStorage.setItem('user', JSON.stringify(user))
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '保存失败')
  } finally {
    savingProfile.value = false
  }
}

// =========================
// 修改密码弹窗
// =========================
const pwdDialogVisible = ref(false)
const pwdFormRef = ref(null)
const savingPwd = ref(false)
const pwdForm = reactive({
  old_password: '',
  new_password: '',
  confirm_password: '',
})

const validatePassword = (rule, value, callback) => {
  if (!value) return callback(new Error('请输入新密码'))
  if (value.length < 8) return callback(new Error('密码至少 8 位'))
  if (!/[A-Z]/.test(value)) return callback(new Error('密码必须包含大写字母'))
  if (!/[a-z]/.test(value)) return callback(new Error('密码必须包含小写字母'))
  if (!/[0-9]/.test(value)) return callback(new Error('密码必须包含数字'))
  callback()
}

const validateConfirm = (rule, value, callback) => {
  if (value !== pwdForm.new_password) {
    callback(new Error('两次输入的密码不一致'))
  } else {
    callback()
  }
}

const pwdRules = {
  old_password: [{ required: true, message: '请输入旧密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { validator: validatePassword, trigger: 'blur' },
  ],
  confirm_password: [
    { required: true, message: '请确认新密码', trigger: 'blur' },
    { validator: validateConfirm, trigger: 'blur' },
  ],
}

const showPwdDialog = () => {
  pwdForm.old_password = ''
  pwdForm.new_password = ''
  pwdForm.confirm_password = ''
  pwdFormRef.value?.resetFields()
  pwdDialogVisible.value = true
}

const handleChangePwd = async () => {
  const valid = await pwdFormRef.value.validate().catch(() => false)
  if (!valid) return

  savingPwd.value = true
  try {
    await changePassword({
      old_password: pwdForm.old_password,
      new_password: pwdForm.new_password,
    })
    ElMessage.success('密码修改成功，下次登录请使用新密码')
    pwdDialogVisible.value = false
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '修改失败')
  } finally {
    savingPwd.value = false
  }
}

onMounted(loadProfile)
</script>

<style scoped>
.section-card {
  max-width: 640px;
}

.card-header {
  font-size: 16px;
  font-weight: 600;
}
</style>
