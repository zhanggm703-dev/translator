// Organization: zhanggaoming
import client from './client'

export function translateText(text, targetLang, sourceLang = 'auto') {
  return client.post('/api/translate', { text, target_lang: targetLang, source_lang: sourceLang })
}

export function uploadDocument(formData, onProgress) {
  return client.post('/api/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 600000,
    onUploadProgress: onProgress,
  })
}

export function getTasks(params = {}) {
  return client.get('/api/tasks', { params })
}

export function getTask(taskId) {
  return client.get(`/api/tasks/${taskId}`)
}

export function pauseTask(taskId) {
  return client.post(`/api/tasks/${taskId}/pause`)
}

export function resumeTask(taskId) {
  return client.post(`/api/tasks/${taskId}/resume`)
}

export function deleteTask(taskId) {
  return client.delete(`/api/tasks/${taskId}`)
}

export function retryTask(taskId) {
  return client.post(`/api/tasks/${taskId}/retry`)
}

export function cancelTask(taskId) {
  return client.post(`/api/tasks/${taskId}/cancel`)
}

export function downloadResultBlob(taskId) {
  // C5: 通过 Authorization header 下载（不再用 URL ?token=，避免 token 进日志/Referer）
  return client.get(`/api/translate/download/${taskId}`, { responseType: 'blob', timeout: 600000 })
}

export function saveBlobResponse(res, filename) {
  const blob = new Blob([res.data])
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename || 'download'
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export function healthCheck() {
  return client.get('/api/health')
}
