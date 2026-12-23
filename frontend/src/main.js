// Organization: zhanggaoming
import { createApp } from 'vue'
import App from './App.vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/dist/locale/zh-cn.mjs'
import 'element-plus/dist/index.css'
import router from './router'
import './api/client'  // 初始化统一 API 客户端
import './styles/global.css'

// =========================
// 按需注册图标
// =========================
import {
  Document,
  Files,
  Collection,
  Notebook,
  Compass,
  Fold,
  Expand,
  UploadFilled,
} from '@element-plus/icons-vue'

// =========================
// 部署后旧会话懒加载已删除的 chunk 会 404：自动刷新到新版本（10s 防循环）
// =========================
window.addEventListener('vite:preloadError', (event) => {
  event.preventDefault()
  const last = Number(sessionStorage.getItem('vite-preload-ts') || 0)
  if (Date.now() - last < 10000) return
  sessionStorage.setItem('vite-preload-ts', String(Date.now()))
  window.location.reload()
})

// =========================
// 版本校验：页面打开、定时（5 分钟）、切回前台时比对服务器最新构建
// 版本不一致（页面代码已过期）→ 自动刷新到最新版，避免常开页面懒加载旧 chunk 404
// =========================
;(function versionGuard() {
  const CURRENT = typeof __BUILD_ID__ !== 'undefined' ? String(__BUILD_ID__) : ''
  if (!CURRENT) return
  let reloading = false
  async function check() {
    if (reloading || CURRENT === '') return
    try {
      const res = await fetch(`/version.json?t=${Date.now()}`, { cache: 'no-store' })
      if (!res.ok) return
      const data = await res.json()
      if (data && data.version && String(data.version) !== CURRENT) {
        reloading = true
        window.location.reload()
      }
    } catch (e) {
      /* 忽略：网络异常不影响使用 */
    }
  }
  check()
  setInterval(check, 5 * 60 * 1000)
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) check()
  })
})()

// =========================
// 创建应用
// =========================
const app = createApp(App)

// =========================
// 全局错误处理
// =========================
app.config.errorHandler = (err, instance, info) => {
  const msg = String(err?.message || err || '')
  if (
    msg.includes('message channel closed') ||
    msg.includes('Extension context invalidated') ||
    msg.includes('Could not establish connection')
  ) {
    return
  }
  console.error('Vue 全局错误:', err)
  console.error('错误组件:', instance)
  console.error('错误信息:', info)
}

const originalOnerror = window.onerror
window.onerror = function (message, source, lineno, colno, error) {
  const msg = String(message || '')
  if (msg.includes('message channel closed') || msg.includes('Extension context invalidated')) {
    return true
  }
  if (originalOnerror) {
    return originalOnerror.apply(this, arguments)
  }
}

app.config.warnHandler = (msg) => {
  if (String(msg).includes('Missing required prop')) return
  console.warn('Vue 警告:', msg)
}

// =========================
// 注册插件
// =========================
app.use(ElementPlus, { size: 'default', locale: zhCn })
app.use(router)

// =========================
// 注册图标
// =========================
const icons = {
  Document,
  Files,
  Collection,
  Notebook,
  Compass,
  Fold,
  Expand,
  UploadFilled,
}
for (const [key, component] of Object.entries(icons)) {
  app.component(key, component)
}

// =========================
// 挂载
// =========================
app.mount('#app')
