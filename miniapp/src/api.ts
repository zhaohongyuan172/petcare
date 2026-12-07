import { shallowRef } from 'vue'
import type { Session } from './types'

const base = String(import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000/api').replace(/\/$/, '')
export const demoMode = import.meta.env.VITE_DEMO_MODE === '1'
export const session = shallowRef<Session | null>(uni.getStorageSync('petcare-session') || null)

export function setSession(data: Session | null) {
  session.value = data
  if (data) uni.setStorageSync('petcare-session', data)
  else uni.removeStorageSync('petcare-session')
}

function describe(value: unknown): string {
  if (typeof value === 'string' && !value.trimStart().startsWith('<')) return value
  if (Array.isArray(value)) return value.map(describe).join(' ')
  if (value && typeof value === 'object') return Object.values(value).map(describe).join(' ')
  return '操作未完成，请稍后重试'
}

function dataOrError<T>(status: number, data: unknown): T {
  if (status >= 200 && status < 300) return data as T
  if (status === 401) setSession(null)
  throw new Error(describe(data))
}

export function request<T>(path: string, method: 'GET' | 'POST' | 'PUT' | 'DELETE' = 'GET', data?: object): Promise<T> {
  return new Promise((resolve, reject) => {
    const token = session.value?.token
    uni.request({
      url: base + path, method, data,
      header: token ? { Authorization: 'Token ' + token } : {},
      success: (result) => {
        try { resolve(dataOrError<T>(result.statusCode, result.data)) }
        catch (error) { reject(error) }
      },
      fail: () => reject(new Error('连接失败，请检查网络和服务地址')),
    })
  })
}

export function upload(path: string, filePath: string, formData: Record<string, string>): Promise<void> {
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: base + path, filePath, name: 'photo', formData,
      header: { Authorization: 'Token ' + (session.value?.token || '') },
      success: (result) => {
        try { dataOrError(result.statusCode, result.data ? JSON.parse(result.data) : null); resolve() }
        catch (error) { reject(error) }
      },
      fail: () => reject(new Error('上传失败，请保留照片并重试')),
    })
  })
}

export function requireLogin() {
  if (session.value) return true
  uni.showToast({ title: '请先登录', icon: 'none' })
  uni.switchTab({ url: '/pages/profile/index' })
  return false
}

export function errorText(value: unknown) {
  return value instanceof Error ? value.message : '操作未完成，请重试'
}

export function intentKey() {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (character) => {
    const digit = Math.floor(Math.random() * 16)
    return (character === 'x' ? digit : (digit & 3) | 8).toString(16)
  })
}
