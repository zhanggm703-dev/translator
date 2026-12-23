// Organization: zhanggaoming
import client from './client'

// ── 翻译记忆库 ──

export function getMemories(params = {}) {
  return client.get('/api/memory', { params })
}

export function createMemory(data) {
  return client.post('/api/memory', data)
}

export function updateMemory(id, data) {
  return client.put(`/api/memory/${id}`, data)
}

export function deleteMemory(id) {
  return client.delete(`/api/memory/${id}`)
}

// ── 术语 ──

export function getTerms(params = {}) {
  return client.get('/api/terms', { params })
}

export function createTerm(data) {
  return client.post('/api/terms', data)
}

export function updateTerm(id, data) {
  return client.put(`/api/terms/${id}`, data)
}

export function deleteTerm(id) {
  return client.delete(`/api/terms/${id}`)
}
