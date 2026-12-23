// Organization: zhanggaoming
import client from './client'

export function login(username, password) {
  return client.post('/api/auth/login', { username, password })
}

export function logout() {
  return client.post('/api/auth/logout')
}

export function getMe() {
  return client.get('/api/auth/me')
}

export function changePassword(data) {
  return client.put('/api/auth/me/password', data)
}

export function updateProfile(data) {
  return client.put('/api/auth/me', data)
}
