import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { AssetDetail as AssetDetailType, AssetStatus, SettingsResponse } from '../api/types'
import { api, notifyAssetsChanged } from '../api/client'
import { MarkdownView } from './MarkdownView'
import { DistillParamsFields } from './DistillParamsFields'
import { EMPTY_DISTILL_FORM, buildParams, type DistillFormState } from '../lib/distillForm'
import { DistillStatusBadge, KindBadge, LevelBadge, SourceBadge, StatusBadge } from './Badge'
import { ErrorState, Spinner, Toast, type NoticeTone } from './States'
import { STATUS_LABELS, describeError, formatCount, formatDateTime } from '../lib/format'

type Busy = 'patch' | 'tags' | 'notes' | 'distill' | 'delete' | null

interface Props {
  assetId: number | null
  settings: SettingsResponse | null
  onChanged: () => void
  /** 状态改成已读 / 归档后告诉父组件，便于自动跳到下一条收件箱资产 */
  onStatusChange: (status: AssetStatus) => void
  onDeleted: (deletedId: number) => void
}

const SCENE_PREFIXES = ['画面', '图中', '镜头', '视频中出现']

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

function TranscriptView({ transcript, clean }: { transcript: string; clean: boolean }) {
  const lines = useMemo(() => transcript.split('\n').map((l) => l.trim()).filter(Boolean), [transcript])
  const visible = clean ? lines.filter((l) => !l.startsWith('http://') && !l.startsWith('https://')) : lines
  return (
    <div className="transcript">
      {visible.map((line, i) => {
        const isUrl = line.startsWith('http')
        const isScene = SCENE_PREFIXES.some((p) => line.startsWith(p))
        if (isUrl) {
          return (
            <p key={i} className="transcript__url muted">
              {line}
            </p>
          )
        }
        return (
          <p key={i} className={clean && isScene ? 'transcript__scene muted' : undefined}>
            {line}
          </p>
        )
      })}
    </div>
  )
}

export function AssetDetail({ assetId, settings, onChanged, onStatusChange, onDeleted }: Props) {
  const [asset, setAsset] = useState<AssetDetailType | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<Busy>(null)
  const [notice, setNotice] = useState<{ tone: NoticeTone; text: string } | null>(null)
  const [notes, setNotes] = useState('')
  const [tagInput, setTagInput] = useState('')
  const [tagErrors, setTagErrors] = useState('')
  const [form, setForm] = useState<DistillFormState>(EMPTY_DISTILL_FORM)
  const [formErrors, setFormErrors] = useState<Partial<Record<keyof DistillFormState, string>>>({})
  const [cleanView, setCleanView] = useState(true)
  const noticeTimer = useRef<number | null>(null)

  const flash = useCallback((tone: NoticeTone, text: string) => {
    setNotice({ tone, text })
    if (noticeTimer.current) window.clearTimeout(noticeTimer.current)
    noticeTimer.current = window.setTimeout(() => setNotice(null), tone === 'err' ? 6000 : 3500)
  }, [])

  useEffect(() => {
    if (assetId === null) {
      setAsset(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    api
      .getAsset(assetId)
      .then((detail) => {
        if (cancelled) return
        setAsset(detail)
        setNotes(detail.notes)
        setTagInput(detail.tags.join(', '))
        setFormErrors({})
      })
      .catch((err: Error) => !cancelled && setError(describeError(err.message)))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [assetId])

  // 蒸馏排队 / 运行中：每 4 秒看一眼，结束后刷新列表
  const distilling = asset?.distill_status === 'queued' || asset?.distill_status === 'running'
  useEffect(() => {
    if (!distilling || assetId === null) return
    const timer = window.setInterval(() => {
      api
        .getAsset(assetId)
        .then((detail) => {
          setAsset((prev) => (prev && prev.id === detail.id ? detail : prev))
          if (detail.distill_status !== 'queued' && detail.distill_status !== 'running') {
            onChanged()
            notifyAssetsChanged()
            flash('ok', `蒸馏${detail.distill_status === 'done' ? '完成' : detail.distill_status === 'skipped' ? '已跳过' : '失败'}`)
          }
        })
        .catch(() => undefined)
    }, 4000)
    return () => window.clearInterval(timer)
  }, [distilling, assetId, onChanged, flash])

  useEffect(() => () => {
    if (noticeTimer.current) window.clearTimeout(noticeTimer.current)
  }, [])

  if (assetId === null)
    return (
      <div className="detail detail--placeholder">
        <p className="muted">从左侧选择一条资产查看转写与笔记。</p>
      </div>
    )
  if (loading && !asset) return <Spinner label="正在打开资产" />
  if (error) return <ErrorState message={error} onRetry={onChanged} />
  if (!asset) return null

  const patch = async (kind: Busy, body: Parameters<typeof api.patchAsset>[1], okText: string) => {
    setBusy(kind)
    try {
      const updated = await api.patchAsset(asset.id, body)
      setAsset(updated)
      if (okText) flash('ok', okText)
      onChanged()
      notifyAssetsChanged()
      if (body.status) onStatusChange(body.status as AssetStatus)
    } catch (err) {
      flash('err', `保存失败：${describeError((err as Error).message)}`)
    } finally {
      setBusy(null)
    }
  }

  const copy = async (text: string, label: string) => {
    const ok = await copyText(text)
    flash(ok ? 'ok' : 'err', ok ? `已复制${label}` : '复制失败，请手动选择文本')
  }

  const copyMarkdown = async () => {
    try {
      await copy(await api.assetMarkdown(asset.id), ' Markdown')
    } catch (err) {
      flash('err', `读取失败：${describeError((err as Error).message)}`)
    }
  }

  // 笔记失焦自动保存，避免切换资产时静默丢失
  const saveNotesOnBlur = async () => {
    if (notes === asset.notes) return
    await patch('notes', { notes }, '笔记已保存')
  }

  const saveTags = async () => {
    const tags = tagInput.split(/[,，]/).map((t) => t.trim()).filter(Boolean)
    if (tags.length > 20) {
      setTagErrors('标签最多 20 个')
      return
    }
    setTagErrors('')
    await patch('tags', { tags }, '标签已保存')
  }

  const runDistill = async () => {
    const { params, errors } = buildParams(form)
    if (Object.keys(errors).length) {
      setFormErrors(errors)
      flash('err', '请先修正蒸馏参数')
      return
    }
    setFormErrors({})
    setBusy('distill')
    try {
      const job = await api.startDistill(asset.id, { skill: form.skill, agent: form.agent, params })
      flash('ok', `已加入蒸馏任务 #${job.id}，这里会自动显示进度`)
      const updated = await api.getAsset(asset.id)
      setAsset(updated)
      onChanged()
    } catch (err) {
      flash('err', `蒸馏任务创建失败：${describeError((err as Error).message)}`)
    } finally {
      setBusy(null)
    }
  }

  const remove = async () => {
    if (!window.confirm(`删除「${asset.title || asset.video_id}」及其 Markdown 文件？此操作不可撤销。`)) return
    setBusy('delete')
    try {
      await api.deleteAsset(asset.id)
      onDeleted(asset.id)
      onChanged()
      notifyAssetsChanged()
    } catch (err) {
      flash('err', `删除失败：${describeError((err as Error).message)}`)
    } finally {
      setBusy(null)
    }
  }

  const agents = settings?.agents ?? ['claude', 'codex']
  const installed = settings?.agents_installed ?? {}
  const effectiveForm: DistillFormState =
    form.agent && agents.includes(form.agent)
      ? form
      : { ...form, agent: settings?.settings.pipeline.distill.agent ?? agents[0] ?? 'claude' }
  const stats = asset.stats
  const notesDirty = notes !== asset.notes

  return (
    <article className="detail" aria-busy={busy !== null}>
      <header className="detail__header">
        <h2 className="detail__title">{asset.title || `未命名作品 ${asset.video_id}`}</h2>
        <p className="detail__meta muted">
          {asset.author_name || '未知作者'}
          {asset.published_at && ` · 发布 ${formatDateTime(asset.published_at * 1000)}`}
          {` · 采集 ${formatDateTime(asset.captured_at)}`}
        </p>
        <p className="detail__meta muted" aria-label="互动数据">
          赞 {formatCount(stats.digg)} · 评论 {formatCount(stats.comment)} · 收藏 {formatCount(stats.collect)} · 分享 {formatCount(stats.share)}
        </p>
        <div className="detail__badges">
          <LevelBadge level={asset.level} />
          <KindBadge kind={asset.content_kind} />
          <StatusBadge status={asset.status} />
          <SourceBadge source={asset.source} />
          <DistillStatusBadge status={asset.distill_status} />
          {asset.tags.map((tag) => (
            <span key={tag} className="badge badge--outline">
              #{tag}
            </span>
          ))}
        </div>
      </header>

      <div className="detail__actions" role="toolbar" aria-label="资产操作">
        <div className="segmented" role="group" aria-label="状态">
          {(['inbox', 'read', 'archived'] as AssetStatus[]).map((s) => (
            <button
              key={s}
              type="button"
              className={`segmented__btn ${asset.status === s ? 'segmented__btn--active' : ''}`}
              aria-pressed={asset.status === s}
              disabled={busy !== null || asset.status === s}
              onClick={() => void patch('patch', { status: s }, `已移到${STATUS_LABELS[s]}`)}
            >
              {STATUS_LABELS[s]}
            </button>
          ))}
        </div>
        <button type="button" className="btn" onClick={() => void copy(asset.transcript, '转写')} disabled={!asset.transcript}>
          复制转写
        </button>
        <button type="button" className="btn" onClick={() => void copyMarkdown()}>
          复制 Markdown
        </button>
        {asset.share_url && (
          <a className="btn btn--link" href={asset.share_url} target="_blank" rel="noreferrer">
            打开抖音
          </a>
        )}
        <span className="spacer" />
        {asset.content_kind !== 'content' && asset.transcript && (
          <button type="button" className="btn" disabled={busy !== null} onClick={() => void patch('patch', { content_kind: 'content' }, '已标为内容视频，可以蒸馏了')}>
            标为内容视频
          </button>
        )}
        <button type="button" className="btn btn--danger" disabled={busy !== null} onClick={() => void remove()}>
          删除
        </button>
      </div>

      <section className="detail__section">
        <div className="detail__section-head">
          <h3>转写</h3>
          {asset.transcript && (
            <label className="check check--small">
              <input type="checkbox" checked={cleanView} onChange={(e) => setCleanView(e.target.checked)} />
              隐藏画面描述里的链接
            </label>
          )}
        </div>
        {asset.transcript ? (
          <TranscriptView transcript={asset.transcript} clean={cleanView} />
        ) : (
          <p className="muted">
            {asset.content_kind === 'visual'
              ? '没有可读的口播内容。'
              : '没有取到转写文本。平台目前只允许获取你自己作品的转写（收藏的他人视频会被拒绝），具体原因见「同步与任务」里对应任务的日志。'}
          </p>
        )}
      </section>

      <section className="detail__section" aria-live="polite">
        <div className="detail__section-head">
          <h3>蒸馏</h3>
          {asset.distill_status === 'failed' && <span className="err">上次蒸馏失败，可在「同步与任务」里看原因或重试</span>}
        </div>
        {asset.distill && (
          <div className="detail__distill-result">
            <MarkdownView markdown={asset.distill} />
          </div>
        )}
        <DistillParamsFields value={effectiveForm} onChange={setForm} agents={agents} agentsInstalled={installed} errors={formErrors} />
        <div className="detail__row">
          <button type="button" className="btn btn--primary" onClick={() => void runDistill()} disabled={busy !== null || !asset.transcript || distilling}>
            {busy === 'distill' ? '正在提交…' : distilling ? '蒸馏进行中…' : asset.distill ? '重新蒸馏' : '开始蒸馏'}
          </button>
          {asset.distill && <span className="muted">重新蒸馏会覆盖当前结果</span>}
        </div>
      </section>

      <section className="detail__section">
        <h3>标签与笔记</h3>
        <div className="detail__tags">
          <label className="field">
            标签（逗号分隔）
            <input
              value={tagInput}
              onChange={(e) => setTagInput(e.target.value)}
              onBlur={() => void saveTags()}
              placeholder="科技, 决策"
              aria-invalid={!!tagErrors}
            />
            {tagErrors && <span className="field__error">{tagErrors}</span>}
          </label>
        </div>
        <label className="field">
          笔记{notesDirty && <span className="muted"> · 未保存（离开输入框自动保存）</span>}
          <textarea
            rows={5}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            onBlur={() => void saveNotesOnBlur()}
            placeholder="记下你的想法，会写进 Markdown 的「笔记」段"
          />
        </label>
      </section>

      {asset.markdown_path && (
        <section className="detail__section detail__file">
          <h3>文件</h3>
          <p className="mono muted" title={asset.markdown_path}>
            {asset.markdown_path}
          </p>
          <button type="button" className="link" onClick={() => void copy(asset.markdown_path, '文件路径')}>
            复制路径
          </button>
        </section>
      )}

      <Toast message={notice?.text ?? ''} tone={notice?.tone ?? 'info'} />
    </article>
  )
}
