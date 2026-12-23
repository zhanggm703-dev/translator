// Organization: zhanggaoming
import { createRouter, createWebHistory } from 'vue-router'
import axios from 'axios'

let _lastCheck = 0
let _lastCheckOk = false

const routes = [
  // =========================
  // 登录（公开）
  // =========================
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录' },
  },

  // =========================
  // 普通用户
  // =========================
  {
    path: '/user',
    component: () => import('@/views/user/UserLayout.vue'),
    redirect: '/user/text',
    children: [
      {
        path: 'text',
        name: 'TextTranslate',
        component: () => import('@/views/user/TextTranslate.vue'),
        meta: { title: '文本翻译' },
      },
      {
        path: 'document',
        name: 'DocumentTranslate',
        component: () => import('@/views/user/DocumentTranslate.vue'),
        meta: { title: '文档翻译' },
      },
      {
        path: 'memory',
        name: 'Memory',
        component: () => import('@/views/user/Memory.vue'),
        meta: { title: '翻译记忆库' },
      },
      {
        path: 'terms',
        name: 'Terms',
        component: () => import('@/views/user/Terms.vue'),
        meta: { title: '术语库' },
      },
      {
        path: 'profile',
        name: 'UserProfile',
        component: () => import('@/views/user/UserProfile.vue'),
        meta: { title: '个人信息' },
      },
    ],
  },

  // =========================
  // 管理员
  // =========================
  {
    path: '/admin',
    component: () => import('@/views/admin/AdminLayout.vue'),
    redirect: '/admin/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'AdminDashboard',
        component: () => import('@/views/admin/AdminDashboard.vue'),
        meta: { title: '监控仪表盘', requiresAdmin: true },
      },
      {
        path: 'translate/text',
        name: 'AdminTextTranslate',
        component: () => import('@/views/user/TextTranslate.vue'),
        meta: { title: '文本翻译', requiresAdmin: true },
      },
      {
        path: 'translate/document',
        name: 'AdminDocumentTranslate',
        component: () => import('@/views/user/DocumentTranslate.vue'),
        meta: { title: '文档翻译', requiresAdmin: true },
      },
      {
        path: 'translate/memory',
        name: 'AdminMemory',
        component: () => import('@/views/user/Memory.vue'),
        meta: { title: '翻译记忆库', requiresAdmin: true },
      },
      {
        path: 'users',
        name: 'AdminUsers',
        component: () => import('@/views/admin/AdminUsers.vue'),
        meta: { title: '用户管理', requiresAdmin: true },
      },
      {
        path: 'terms',
        name: 'AdminTerms',
        component: () => import('@/views/admin/AdminTerms.vue'),
        meta: { title: '术语管理', requiresAdmin: true },
      },
      {
        path: 'logs',
        name: 'AdminLogs',
        component: () => import('@/views/admin/AdminLogs.vue'),
        meta: { title: '操作日志', requiresAdmin: true },
      },
      {
        path: 'settings',
        name: 'AdminSettings',
        component: () => import('@/views/admin/Settings.vue'),
        meta: { title: '设置', requiresAdmin: true },
      },
      {
        path: 'profile',
        name: 'AdminProfile',
        component: () => import('@/views/admin/AdminProfile.vue'),
        meta: { title: '管理员信息', requiresAdmin: true },
      },
    ],
  },

  // =========================
  // 根路径重定向
  // =========================
  {
    path: '/',
    redirect: '/login',
  },

  // =========================
  // 404
  // =========================
  {
    path: '/:pathMatch(.*)*',
    redirect: '/login',
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

// =========================
// 全局路由守卫
// =========================
router.beforeEach(async (to, from, next) => {
  const token = sessionStorage.getItem('token')
  let user = {}
  try {
    user = JSON.parse(sessionStorage.getItem('user') || '{}')
  } catch {
    user = {}
  }

  document.title = to.meta.title
    ? `${to.meta.title} - 翻译平台`
    : '翻译平台'

  if (to.path === '/login') {
    if (token && user.role) {
      return next(user.role === 'admin' ? '/admin/dashboard' : '/user/text')
    }
    return next()
  }

  if (!token) {
    return next(`/login?redirect=${encodeURIComponent(to.fullPath)}`)
  }

  // 每 30s 检查一次用户状态（是否被禁用）
  const now = Date.now()
  if (now - _lastCheck > 30000) {
    _lastCheck = now
    try {
      const res = await axios.get('/api/auth/me', {
        headers: { Authorization: `Bearer ${token}` }
      })
      _lastCheckOk = res.data?.is_active !== false
      if (!_lastCheckOk) {
        sessionStorage.removeItem('token')
        sessionStorage.removeItem('user')
        return next('/login?disabled=1')
      }
    } catch (e) {
      // 网络错误时放行，不因一次请求失败踢出用户
      _lastCheckOk = true
    }
  }

  if (to.meta.requiresAdmin && user.role !== 'admin') {
    return next('/user/text')
  }

  if (to.path.startsWith('/user') && user.role === 'admin') {
    return next('/admin/dashboard')
  }

  next()
})

export default router
