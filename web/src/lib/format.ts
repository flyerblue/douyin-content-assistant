import type { AssetStatus, ContentKind, JobStatus, Level, TriggerSource } from '../api/types'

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

export const LEVEL_LABELS: Record<Level, string> = {
  save: '保存',
  parse: '解析',
  distill: '蒸馏',
}

export const LEVEL_OPTIONS: { value: Level; label: string; hint: string }[] = [
  { value: 'save', label: '保存', hint: '只取转写并落成 Markdown，不蒸馏' },
  { value: 'parse', label: '解析', hint: '分类后，内容视频按默认方式选择性蒸馏' },
  { value: 'distill', label: '蒸馏', hint: '总是蒸馏：有提示词按提示词，否则默认方式' },
]

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  queued: '排队中',
  running: '运行中',
  done: '完成',
  failed: '失败',
}

export const RUN_STATUS_LABELS: Record<string, string> = {
  ok: '正常',
  partial: '部分失败',
  failed: '失败',
  running: '进行中',
}

export const STAGE_LABELS: Record<string, string> = {
  fetch: '拉取转写',
  classify: '内容分类',
  structure: '生成 Markdown',
  distill: 'AI 蒸馏',
  notify: '发送通知',
  log: '记录',
}

export const DISTILL_STATUS_LABELS: Record<string, string> = {
  none: '未蒸馏',
  queued: '蒸馏排队中',
  running: '蒸馏中',
  done: '已蒸馏',
  skipped: '内容不足，已跳过',
  failed: '蒸馏失败',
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

export function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] ?? stage
}

/** 把服务端的英文校验堆栈翻成用户能懂的话；认不出来就原样返回。 */
export function describeError(message: string): string {
  if (/validation error/i.test(message)) {
    const field = message.match(/Settings\s+([\w.]+)/)?.[1]
    if (field) {
      const label = field
        .replace(/^triggers\./, '触发：')
        .replace(/^pipeline\./, '管线：')
        .replace(/^agents\./, 'Agent：')
        .replace(/\./g, ' · ')
        .replace(/poll_page_size/g, '每次检查条数')
        .replace(/comment_lookback_hours/g, '评论回看小时')
        .replace(/min_spoken_chars/g, '口播字数阈值')
        .replace(/timeout_seconds/g, '超时秒数')
      const range = message.match(/less_than_or_equal_to\s+(\d+)|greater_than_or_equal_to\s+(\d+)/)
      const hint = range ? `，允许范围见输入框说明（${range[1] ? `最大 ${range[1]}` : `最小 ${range[2]}`}）` : ''
      return `「${label}」填得不合法${hint}`
    }
    return '有字段填得不合法，请检查标红的输入框'
  }
  if (/AUTH_|登录|reauth/i.test(message)) return '抖音 CLI 登录态失效：在终端执行 douyin-open-cli auth login 重新扫码'
  if (/NOT_FOUND|找不到 douyin-open-cli/.test(message)) return '没找到抖音官方 CLI：请先安装，或在设置里填写路径'
  if (/TIMEOUT/.test(message)) return '处理超时：可以稍后重试，或在设置里调大超时时间'
  return message
}
