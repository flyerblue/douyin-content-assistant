import type { AssetStatus, ContentKind, JobStatus, TriggerSource } from '../api/types'

export const STATUS_LABELS: Record<AssetStatus, string> = {
  inbox: '收件箱',
  read: '已读',
  archived: '归档',
}

export const KIND_LABELS: Record<ContentKind, string> = {
  content: '内容',
  visual: '纯画面',
  unknown: '未分类',
}

export const SOURCE_LABELS: Record<TriggerSource, string> = {
  favorite: '收藏',
  like: '点赞',
  comment: '评论',
}

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  queued: '排队中',
  running: '运行中',
  done: '完成',
  failed: '失败',
}

export function formatDateTime(ms: number | null | undefined): string {
  if (!ms) return '—'
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function formatDuration(start: number | null, end: number | null): string {
  if (start === null || end === null || end < start) return '—'
  const seconds = Math.round((end - start) / 1000)
  if (seconds < 60) return `${seconds} 秒`
  return `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`
}

export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—'
  if (n >= 10000) return `${(n / 10000).toFixed(1)} 万`
  return String(n)
}

export function displayTitle(title: string, videoId: string): string {
  const trimmed = title.trim()
  return trimmed || `未命名作品 ${videoId}`
}
