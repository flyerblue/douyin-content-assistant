import type { ReactNode } from 'react'
import type { AssetStatus, ContentKind, JobStatus, Level, TriggerSource } from '../api/types'
import { DISTILL_STATUS_LABELS, JOB_STATUS_LABELS, KIND_LABELS, LEVEL_LABELS, SOURCE_LABELS, STATUS_LABELS } from '../lib/format'

export type Tone = 'neutral' | 'accent' | 'ok' | 'warn' | 'err'

export function Badge({ tone = 'neutral', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span className={`badge badge--${tone}`} title={title}>
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: AssetStatus }) {
  const tone: Tone = status === 'inbox' ? 'accent' : status === 'read' ? 'ok' : 'neutral'
  return <Badge tone={tone}>{STATUS_LABELS[status]}</Badge>
}

export function KindBadge({ kind }: { kind: ContentKind }) {
  const tone: Tone = kind === 'content' ? 'ok' : kind === 'visual' ? 'neutral' : 'warn'
  return <Badge tone={tone}>{KIND_LABELS[kind]}</Badge>
}

export function SourceBadge({ source }: { source: TriggerSource }) {
  return <Badge tone="neutral">{SOURCE_LABELS[source]}</Badge>
}

export function LevelBadge({ level }: { level: Level | '' }) {
  if (!level) return null
  const tone: Tone = level === 'distill' ? 'accent' : level === 'parse' ? 'neutral' : 'neutral'
  return (
    <Badge tone={tone} title={`触发层级：${LEVEL_LABELS[level]}`}>
      {LEVEL_LABELS[level]}
    </Badge>
  )
}

export function DistillStatusBadge({ status }: { status: string }) {
  if (!status || status === 'none') return null
  const tone: Tone =
    status === 'done' ? 'ok' : status === 'failed' ? 'err' : status === 'skipped' ? 'warn' : 'accent'
  return <Badge tone={tone}>{DISTILL_STATUS_LABELS[status] ?? status}</Badge>
}

export function JobStatusBadge({ status }: { status: JobStatus }) {
  const tone: Tone =
    status === 'done' ? 'ok' : status === 'failed' ? 'err' : status === 'running' ? 'accent' : 'neutral'
  return <Badge tone={tone}>{JOB_STATUS_LABELS[status]}</Badge>
}
