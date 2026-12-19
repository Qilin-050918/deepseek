import axios from 'axios'

export const api = axios.create({ baseURL: '/api', timeout: 5000 })

export async function requestHeaders(): Promise<Record<string, string>> {
  // 登录和退出都会轮换令牌；写入前取当前值，不持久化到本地存储。
  const { data } = await api.get<{ csrf_token: string }>('/auth/csrf')
  return { 'X-CSRF-Token': data.csrf_token }
}

export async function post<T>(path: string, data?: unknown): Promise<T> {
  const response = await api.post<T>(path, data, { headers: await requestHeaders() })
  return response.data
}

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error) && typeof error.response?.data?.message === 'string') {
    return error.response.data.message
  }
  return '无法连接后端，请稍后重试'
}

export type Effort = 'auto' | 'off' | 'on' | 'low' | 'medium' | 'high'

export interface ModelInfo {
  alias: string
  label: string
  enabled: boolean
  reason: string | null
  tools: boolean
  efforts: Effort[]
}

export interface ModelSelection { alias: string; effort: Effort }

export async function getModels(): Promise<ModelInfo[]> {
  const { data } = await api.get<{ models: ModelInfo[] }>('/models')
  if (!Array.isArray(data?.models)) throw new Error('模型列表响应异常')
  return data.models
}

export async function getHealth(): Promise<{ status: 'ok' }> {
  const { data } = await api.get('/health')
  if (data?.status !== 'ok') throw new Error('健康检查响应异常')
  return data
}
