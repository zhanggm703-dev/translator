// Organization: zhanggaoming
import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'

// =========================
// 统一 API 客户端
// =========================
const client = axios.create({
  baseURL: '',
  timeout: 30000,
})

// 401 防重复跳转锁
let _redirecting = false

// 请求拦截器：自动带 token
client.interceptors.request.use(
  (config) => {
    const token = sessionStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// 响应拦截器：统一错误处理
client.interceptors.response.use(
  (response) => response,
  (error) => {
    if (!error.response) {
      ElMessage.error('网络连接失败，请检查网络')
      console.error('网络连接失败:', error.message)
    } else {
      const { status, data } = error.response
      const detail = data?.detail || data?.message || '未知错误'

      switch (status) {
        case 400:
          ElMessage.warning(`请求错误: ${detail}`)
          break
        case 401:
          if (!_redirecting) {
            _redirecting = true
            sessionStorage.removeItem('token')
            sessionStorage.removeItem('user')
            ElMessage.error('登录已过期，请重新登录')
            router.push('/login').finally(() => { _redirecting = false })
          }
          break
        case 403:
          ElMessage.error(detail || '拒绝访问')
          break
        case 404:
          ElMessage.warning('资源不存在')
          break
        case 413:
          ElMessage.error('文件过大')
          break
        case 422:
          ElMessage.warning(`参数错误: ${detail}`)
          break
        case 429:
          ElMessage.warning(detail || '请求过于频繁，请稍后重试')
          break
        case 500:
          ElMessage.error(`服务器错误: ${detail}`)
          break
        case 502:
        case 503:
        case 504:
          ElMessage.error('服务暂时不可用，请稍后重试')
          break
        default:
          ElMessage.error(`请求失败: ${detail}`)
      }
    }
    return Promise.reject(error)
  }
)

export default client
