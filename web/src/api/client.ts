import type {
  AssetDetail,
  AssetFilters,
  AssetListResponse,
  CliCheck,
  DistillRequest,
  Job,
  Run,
  SettingsResponse,
  SystemStatus,
  TriggerEvent,
} from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// 服务只认本机 Host；写请求要带每次启动随机生成的令牌（页面从 /api/session 取，同源才读得到）
let tokenPromise: Promise<string> | null = null

function sessionToken(): Promise<string> {
  if (!tokenPromise) {
    tokenPromise = fetch('/api/session')
      .then((r) => r.json())
      .then((body: { token?: string }) => body.token ?? '')
      .catch(() => '')
  }
  return tokenPromise
}

export function resetSessionToken(): void {
  tokenPromise = null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? 'GET').toUpperCase()
  const headers: Record<string, string> = { 'Content-Type': 'application/json', ...(init?.headers as object | undefined) }
  if (method !== 'GET') headers['X-DCA-Token'] = await sessionToken()
  let response: Response
  try {
    response = await fetch(path, { ...init, headers })
  } catch (err) {
    throw new ApiError(0, `无法连接本地服务：${(err as Error).message}`)
  }
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) detail = body.detail.map((d) => d.msg ?? JSON.stringify(d)).join('；')
    } catch {
      // 非 JSON 错误体，保留状态文本
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export interface Api {
  listAssets(filters: AssetFilters): Promise<AssetListResponse>
  getAsset(id: number): Promise<AssetDetail>
  patchAsset(id: number, body: { status?: string; notes?: string; tags?: string[]; content_kind?: string }): Promise<AssetDetail>
  deleteAsset(id: number): Promise<{ ok: boolean }>
  assetMarkdown(id: number): Promise<string>
  startDistill(id: number, body: DistillRequest): Promise<Job>
  exportUrl(format: 'json' | 'md'): string
  listTags(): Promise<{ name: string; count: number }[]>
  listJobs(status?: string): Promise<{ items: Job[]; total: number }>
  retryJob(id: number): Promise<Job>
  listEvents(): Promise<TriggerEvent[]>
  pollNow(): Promise<Run>
  listRuns(): Promise<Run[]>
  getSettings(): Promise<SettingsResponse>
  updateSettings(body: unknown): Promise<SettingsResponse>
  testNotify(): Promise<{ ok: boolean; provider: string; detail: string }>
  status(): Promise<SystemStatus>
  cliCheck(): Promise<CliCheck>
}

function buildQuery(filters: AssetFilters): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== '' && value !== null) params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

export const api: Api = {
  listAssets: (filters) => request(`/api/assets${buildQuery(filters)}`),
  getAsset: (id) => request(`/api/assets/${id}`),
  patchAsset: (id, body) =>
    request(`/api/assets/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteAsset: (id) => request(`/api/assets/${id}`, { method: 'DELETE' }),
  assetMarkdown: async (id) => {
    const response = await fetch(`/api/assets/${id}/markdown`)
    if (!response.ok) throw new ApiError(response.status, '读取 Markdown 失败')
    return response.text()
  },
  startDistill: (id, body) =>
    request(`/api/assets/${id}/distill`, { method: 'POST', body: JSON.stringify(body) }),
  exportUrl: (format) => `/api/assets/export?format=${format}`,
  listTags: () => request('/api/tags'),
  listJobs: (status) => request(`/api/jobs${status ? `?status=${encodeURIComponent(status)}` : ''}`),
  retryJob: (id) => request(`/api/jobs/${id}/retry`, { method: 'POST' }),
  listEvents: () => request('/api/triggers/events'),
  pollNow: () => request('/api/triggers/poll', { method: 'POST' }),
  listRuns: () => request('/api/runs'),
  getSettings: () => request('/api/settings'),
  updateSettings: (body) => request('/api/settings', { method: 'PUT', body: JSON.stringify(body) }),
  testNotify: () => request('/api/notify/test', { method: 'POST' }),
  status: () => request('/api/system/status'),
  cliCheck: () => request('/api/system/cli-check', { method: 'POST' }),
}

/** 资产增删改后广播一下，侧栏计数、其它页面自己决定要不要刷新。 */
export function notifyAssetsChanged(): void {
  window.dispatchEvent(new CustomEvent('dca:assets-changed'))
}
