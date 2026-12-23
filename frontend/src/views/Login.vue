<!-- Organization: zhanggaoming -->
<template>
  <div class="login-page">
    <!-- 动态背景 -->
    <div class="login-bg">
      <div class="bg-shape shape-1"></div>
      <div class="bg-shape shape-2"></div>
      <div class="bg-shape shape-3"></div>
    </div>

    <!-- 登录卡片 -->
    <div class="login-card">
      <div class="card-header">
        <div class="logo-icon">
          <svg viewBox="0 0 48 48" fill="none" width="48" height="48">
            <rect width="48" height="48" rx="14" fill="url(#logo-grad)"/>
            <path d="M14 18h6l2 12H16l-2-12zm10 0h6l2 12H26l-2-12zm-6 16l3-12h6l-3 12h-6z" fill="#fff" opacity="0.9"/>
            <defs><linearGradient id="logo-grad" x1="0" y1="0" x2="48" y2="48"><stop stop-color="#2563eb"/><stop offset="1" stop-color="#0f766e"/></linearGradient></defs>
          </svg>
        </div>
        <h1>翻译平台</h1>
        <p>Translator Enterprise Platform</p>
      </div>

      <el-form ref="formRef" :model="form" :rules="rules" @submit.prevent="handleLogin">
        <el-form-item prop="username">
          <el-input
            v-model="form.username"
            placeholder="用户名"
            :prefix-icon="User"
            size="large"
            class="login-input"
          />
        </el-form-item>

        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="密码"
            :prefix-icon="Lock"
            size="large"
            show-password
            class="login-input"
            @keyup.enter="handleLogin"
          />
        </el-form-item>

        <el-form-item>
          <el-button
            type="primary"
            size="large"
            :loading="loading"
            @click="handleLogin"
            class="login-btn"
          >
            <span v-if="!loading">登 录</span>
          </el-button>
        </el-form-item>
      </el-form>
      <div class="login-version">v{{ pkg.version }}</div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { User, Lock } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { login } from '@/api/auth'
import pkg from '../../package.json'

const router = useRouter()
const route = useRoute()

onMounted(() => {
  if (route.query.disabled === '1') {
    ElMessage.error('账户已被管理员禁用，请联系管理员')
    router.replace({ path: '/login', query: {} })
  }
})
const formRef = ref(null)
const loading = ref(false)

const form = reactive({ username: '', password: '' })

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

const handleLogin = async () => {
  if (loading.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    const res = await login(form.username, form.password)
    const { token, user } = res.data
    sessionStorage.setItem('token', token)
    sessionStorage.setItem('user', JSON.stringify(user))
    ElMessage.success(`欢迎回来，${user.username}！`)
    const redirect = route.query.redirect
    if (redirect) { router.push(redirect) }
    else if (user.role === 'admin') { router.push('/admin/users') }
    else { router.push('/user/text') }
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  overflow: hidden;
  background: linear-gradient(135deg, #0b1b33 0%, #12345a 52%, #0e7490 140%);
}

/* ── 动态背景形状 ── */
.login-bg { position: absolute; inset: 0; overflow: hidden; }
.bg-shape {
  position: absolute;
  border-radius: 50%;
  filter: blur(80px);
  opacity: .25;
  animation: float 20s infinite ease-in-out;
}
.shape-1 {
  width: 500px; height: 500px;
  background: #2563eb;
  top: -10%; left: -5%;
}
.shape-2 {
  width: 400px; height: 400px;
  background: #0f766e;
  bottom: -5%; right: -5%;
  animation-delay: -7s;
  animation-duration: 25s;
}
.shape-3 {
  width: 300px; height: 300px;
  background: #60a5fa;
  top: 40%; left: 60%;
  animation-delay: -14s;
  animation-duration: 18s;
}
@keyframes float {
  0%, 100% { transform: translate(0, 0) scale(1); }
  33% { transform: translate(30px, -40px) scale(1.1); }
  66% { transform: translate(-20px, 30px) scale(.9); }
}

/* ── 卡片 ── */
.login-card {
  position: relative;
  z-index: 1;
  width: 420px;
  padding: 44px 40px 36px;
  background: rgba(13,32,57,.72);
  backdrop-filter: blur(24px);
  -webkit-backdrop-filter: blur(24px);
  border: 1px solid rgba(255,255,255,.18);
  border-radius: 20px;
  box-shadow: 0 24px 64px rgba(0,0,0,.4), inset 0 1px 0 rgba(255,255,255,.08);
}

.card-header { text-align: center; margin-bottom: 32px; }
.logo-icon { margin-bottom: 16px; display: inline-block; }
.card-header h1 {
  margin: 0 0 4px;
  font-size: 26px;
  font-weight: 700;
  color: #fff;
  letter-spacing: 2px;
}
.card-header p {
  margin: 0;
  font-size: 13px;
  color: rgba(255,255,255,.5);
  letter-spacing: 1px;
}

/* ── 输入框 ── */
.login-input :deep(.el-input__wrapper) {
  background: rgba(255,255,255,.08) !important;
  border: 1px solid rgba(255,255,255,.12) !important;
  box-shadow: none !important;
  border-radius: 10px !important;
  transition: all .25s;
}
.login-input :deep(.el-input__wrapper:hover) {
  border-color: rgba(255,255,255,.25) !important;
}
.login-input :deep(.el-input__wrapper.is-focus) {
  border-color: #60a5fa !important;
  box-shadow: 0 0 0 3px rgba(96,165,250,.25) !important;
}
.login-input :deep(input) { color: #fff !important; }
.login-input :deep(input::placeholder) { color: rgba(255,255,255,.35) !important; }
.login-input :deep(.el-input__prefix) { color: rgba(255,255,255,.4); }

/* ── 按钮 ── */
.login-btn {
  width: 100%;
  height: 46px !important;
  border-radius: 10px !important;
  font-size: 16px !important;
  font-weight: 600 !important;
  letter-spacing: 2px;
  background: linear-gradient(135deg, #2563eb, #1d4ed8) !important;
  border: none !important;
  transition: all .25s !important;
}
.login-btn:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(37,99,235,.4) !important;
}

/* 版本号 */
.login-version {
  text-align: center;
  font-size: 12px;
  color: rgba(255,255,255,.3);
  margin-top: 20px;
}
</style>
