// Organization: zhanggaoming
import client from './client'

// ── 监控指标 ──

// 统一仪表盘（一次获取实时 + 历史）
export function getDashboard(minutes = 30) {
  return client.get('/api/admin/dashboard', { params: { minutes } })
}

export function getMetrics() {
  return client.get('/api/admin/metrics')
}

export function getMetricsHistory(params = {}) {
  return client.get('/api/admin/metrics/history', { params })
}

export function getContainerMetrics(minutes = 30) {
  return client.get('/api/admin/metrics/containers', { params: { minutes } })
}

export function getStats() {
  return client.get('/api/admin/stats')
}

export function getDailyStats() {
  return client.get('/api/admin/stats/daily')
}

export function getMemoryStats() {
  return client.get('/api/admin/stats/memory')
}

// ── 用户管理 ──

export function getUsers(params = {}) {
  return client.get('/api/admin/users', { params })
}

export function createUser(data) {
  return client.post('/api/admin/users', data)
}

export function updateUser(id, data) {
  return client.put(`/api/admin/users/${id}`, data)
}

export function toggleUserStatus(id, data) {
  return client.put(`/api/admin/users/${id}/status`, data)
}

export function resetUserPassword(id, data) {
  return client.put(`/api/admin/users/${id}/password`, data)
}

export function deleteUser(id) {
  return client.delete(`/api/admin/users/${id}`)
}

// ── 操作日志 ──

export function getLogs(params = {}) {
  return client.get('/api/admin/logs', { params })
}

// ── 翻译历史 ──

export function getTranslationHistory(params = {}) {
  return client.get('/api/tasks', { params })
}

// ── 引擎配置 ──

export function getEngineConfig() {
  return client.get('/api/admin/engine')
}

export function updateEngineConfig(data) {
  return client.put('/api/admin/engine', data)
}

// ── 并发控制 ──

export function getConcurrency() {
  return client.get('/api/admin/doc-concurrency')
}

export function updateConcurrency(data) {
  return client.put('/api/admin/doc-concurrency', data)
}

export function getActiveDocTasks() {
  return client.get('/api/admin/doc-concurrency/tasks')
}

export function forceDeleteDocTask(taskId) {
  return client.delete(`/api/admin/doc-concurrency/tasks/${taskId}`)
}

// ── 模型管理 ──

export function getModels() {
  return client.get('/api/admin/models')
}

export function verifyModel(data) {
  return client.post('/api/admin/models/verify', data)
}

export function pullModel(data) {
  return client.post('/api/admin/models/pull', data)
}

export function getPullProgress(taskId) {
  return client.get(`/api/admin/models/pull/${taskId}`)
}

export function deleteModel(engine, model) {
  return client.delete(`/api/admin/models/${engine}/${encodeURIComponent(model)}`)
}

export function getPullTasks() {
  return client.get('/api/admin/models/pull-tasks')
}

export function controlPullTask(taskId, action) {
  return client.post(`/api/admin/models/pull/${taskId}/action`, { action })
}
