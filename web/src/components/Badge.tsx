import type { ReactNode } from 'react'
import type { AssetStatus, ContentKind, JobStatus, TriggerSource } from '../api/types'
import { JOB_STATUS_LABELS, KIND_LABELS, SOURCE_LABELS, STATUS_LABELS } from '../lib/format'

type Tone = 'neutral' | 'accent' | 'ok' | 'warn' | 'err'

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge badge--${tone}`}>{children}</span>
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

export function JobStatusBadge({ status }: { status: JobStatus }) {
  const tone: Tone =
    status === 'done' ? 'ok' : status === 'failed' ? 'err' : status === 'running' ? 'accent' : 'neutral'
  return <Badge tone={tone}>{JOB_STATUS_LABELS[status]}</Badge>
}
