// 与后端 api/schemas.py 一一对应；字段名保持 snake_case，减少映射层。

export type ContentKind = 'visual' | 'content' | 'unknown'
export type AssetStatus = 'inbox' | 'read' | 'archived'
export type TriggerSource = 'favorite' | 'like' | 'comment'
export type JobStatus = 'queued' | 'running' | 'done' | 'failed'
export type Level = 'save' | 'parse' | 'distill'
export type SkillName = 'none' | 'cangjie' | 'nuwa' | 'agent'

export interface AssetListItem {
  id: number
  video_id: string
  source: TriggerSource
  title: string
  description: string
  author_name: string
  author_unique_id: string
  cover_url: string
  share_url: string
  published_at: number | null
  captured_at: number
  content_kind: ContentKind
  status: AssetStatus
  level: Level | ''
  transcript_chars: number
  has_markdown: boolean
  distill_status: string
  stats: Record<string, number>
  updated_at: number
  tags: string[]
}

export interface AssetDetail extends AssetListItem {
  caption: string
  transcript: string
  markdown_path: string
  distill: string
  notes: string
}

export interface AssetListResponse {
  items: AssetListItem[]
  total: number
  page: number
  page_size: number
}

export interface AssetFilters {
  q?: string
  kind?: string
  status?: string
  tag?: string
  source?: string
  level?: string
  page?: number
  page_size?: number
}

export interface JobLogEntry {
  ts: number
  stage: string
  message: string
}

export interface Job {
  id: number
  kind: 'pipeline' | 'distill' | string
  asset_id: number | null
  asset_title: string | null
  status: JobStatus
  stage: string
  error: string
  log: JobLogEntry[]
  params: Record<string, unknown>
  created_at: number
  started_at: number | null
  finished_at: number | null
}

export interface Run {
  id: number
  started_at: number
  finished_at: number | null
  status: 'ok' | 'partial' | 'failed' | string
  found: number
  created: number
  message: string
}

export interface TriggerEvent {
  id: number
  source: TriggerSource
  video_id: string
  comment_cid: string
  comment_text: string
  prompt: string
  level: Level | ''
  occurred_at: number
  processed_at: number | null
  job_id: number | null
  asset_id: number | null
}

export interface SystemStatus {
  version: string
  data_dir: string
  web_dist: boolean
  cli: { path: string; available: boolean }
  scheduler: { alive: boolean; next_poll_at: number | null; last_error: string; interval_minutes: number }
  worker: { alive: boolean; processed: number }
  counts: { total: number; inbox: number; content: number; visual: number }
}

export interface CliCheck {
  available: boolean
  path: string
  logged_in: boolean | null
  credential_status: string
  expires_at: string
  error: string
}

export interface TriggerLevel {
  prefix: string
  level: Level
  label: string
}

export interface Settings {
  cli_path: string
  poll_interval_minutes: number
  poll_on_startup: boolean
  triggers: {
    favorite: boolean
    like: boolean
    comment: boolean
    levels: TriggerLevel[]
    favorite_level: Level
    like_level: Level
    comment_lookback_hours: number
    poll_page_size: number
  }
  pipeline: {
    classify: { strategy: 'heuristic' | 'none'; min_spoken_chars: number }
    structure: { enabled: boolean }
    distill: {
      skill: SkillName
      agent: string
      params: Record<string, unknown>
      min_spoken_chars: number
    }
    notify: { provider: 'none' | 'wecom'; webhook: string; on_new_asset: boolean; on_job_failed: boolean }
  }
  skills: { cangjie_path: string; nuwa_path: string }
  agents: { commands: Record<string, string[]>; timeout_seconds: number; max_prompt_chars: number }
  host: string
  port: number
}

export interface SettingsResponse {
  settings: Settings
  cli_path_resolved: string
  cli_available: boolean
  skills: { cangjie: boolean; nuwa: boolean }
  agents: string[]
  agents_installed: Record<string, boolean>
}

export interface DistillRequest {
  skill: Exclude<SkillName, 'none'>
  agent: string
  params: Record<string, unknown>
}
