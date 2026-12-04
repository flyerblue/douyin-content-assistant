import { useEffect, useState } from 'react'
import type { AssetDetail, AssetStatus, DistillRequest } from '../api/types'
import { api } from '../api/client'
import { MarkdownView } from './MarkdownView'
import { KindBadge, SourceBadge, StatusBadge } from './Badge'
import { ErrorState, Spinner } from './States'
import { STATUS_LABELS, formatCount, formatDateTime } from '../lib/format'

interface Props {
  assetId: number | null
  onChanged: () => void
}

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

const SKILL_OPTIONS: { value: DistillRequest['skill']; label: string; needs: string }[] = [
  { value: 'cangjie', label: '仓颉 · 蒸馏方法论', needs: '可选参数，如 {"focus": "决策框架", "max_units": 6}' },
  { value: 'nuwa', label: '女娲 · 提炼思维框架', needs: '必填 {"subject": "人物或主题"}' },
  { value: 'agent', label: '自定义提示词', needs: '必填 {"prompt": "你要 agent 做什么"}' },
]

export function AssetDetail({ assetId, onChanged }: Props) {
  const [asset, setAsset] = useState<AssetDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [notes, setNotes] = useState('')
  const [tagInput, setTagInput] = useState('')
  const [skill, setSkill] = useState<DistillRequest['skill']>('cangjie')
  const [paramsText, setParamsText] = useState('{}')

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
        setSkill('cangjie')
      })
      .catch((err: Error) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [assetId])

  if (assetId === null)
    return (
      <div className="detail detail--placeholder">
        <p className="muted">从左侧选择一条资产查看转写与笔记。</p>
      </div>
    )
  if (loading && !asset) return <Spinner label="正在打开资产" />
  if (error) return <ErrorState message={error} onRetry={onChanged} />
  if (!asset) return null

  const flash = (message: string) => {
    setNotice(message)
    window.setTimeout(() => setNotice(''), 2500)
  }

  const patch = async (body: Parameters<typeof api.patchAsset>[1], message: string) => {
    setBusy(true)
    try {
      const updated = await api.patchAsset(asset.id, body)
      setAsset(updated)
      flash(message)
      onChanged()
    } catch (err) {
      flash(`保存失败：${(err as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  const copy = async (text: string, label: string) => {
    const ok = await copyText(text)
    flash(ok ? `已复制${label}` : `复制失败，请手动选择文本`)
  }

  const copyMarkdown = async () => {
    try {
      await copy(await api.assetMarkdown(asset.id), ' Markdown')
    } catch (err) {
      flash(`读取失败：${(err as Error).message}`)
    }
  }

  const saveNotes = async () => patch({ notes }, '笔记已保存')

  const saveTags = async () => {
    const tags = tagInput.split(/[,，]/).map((t) => t.trim()).filter(Boolean)
    await patch({ tags }, '标签已保存')
  }

  const runDistill = async () => {
    let params: Record<string, unknown>
    try {
      params = paramsText.trim() ? (JSON.parse(paramsText) as Record<string, unknown>) : {}
    } catch {
      flash('参数不是合法 JSON')
      return
    }
    setBusy(true)
    try {
      const job = await api.startDistill(asset.id, { skill, agent: 'claude', params })
      flash(`已加入蒸馏任务 #${job.id}，可到「任务」页查看进度`)
      onChanged()
    } catch (err) {
      flash(`蒸馏任务创建失败：${(err as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (!window.confirm(`删除「${asset.title || asset.video_id}」及其 Markdown 文件？此操作不可撤销。`)) return
    setBusy(true)
    try {
      await api.deleteAsset(asset.id)
      onChanged()
    } catch (err) {
      flash(`删除失败：${(err as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  const needs = SKILL_OPTIONS.find((o) => o.value === skill)?.needs ?? ''
  const stats = asset.stats

  return (
    <article className="detail" aria-busy={busy}>
      <header className="detail__header">
        <h2 className="detail__title">{asset.title || `未命名作品 ${asset.video_id}`}</h2>
        <p className="detail__meta muted">
          {asset.author_name || '未知作者'}
          {asset.published_at && ` · 发布 ${formatDateTime(asset.published_at * 1000)}`}
          {` · 采集 ${formatDateTime(asset.captured_at)}`}
        </p>
        <p className="detail__meta muted" aria-label="互动数据">
          赞 {formatCount(stats.digg)} · 评论 {formatCount(stats.comment)} · 收藏 {formatCount(stats.collect)} · 分享{' '}
          {formatCount(stats.share)}
        </p>
        <div className="detail__badges">
          <KindBadge kind={asset.content_kind} />
          <StatusBadge status={asset.status} />
          <SourceBadge source={asset.source} />
          {asset.tags.map((tag) => (
            <span key={tag} className="badge badge--outline">
              #{tag}
            </span>
          ))}
        </div>
      </header>

      <div className="detail__actions" role="toolbar" aria-label="资产操作">
        <label className="inline-field">
          状态
          <select
            value={asset.status}
            onChange={(e) => void patch({ status: e.target.value as AssetStatus }, `已移到${STATUS_LABELS[e.target.value as AssetStatus]}`)}
          >
            {(Object.keys(STATUS_LABELS) as AssetStatus[]).map((key) => (
              <option key={key} value={key}>
                {STATUS_LABELS[key]}
              </option>
            ))}
          </select>
        </label>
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
        <button type="button" className="btn btn--danger" onClick={() => void remove()}>
          删除
        </button>
      </div>
      <p className="detail__notice" role="status" aria-live="polite">
        {notice}
      </p>

      <section className="detail__section">
        <h3>转写</h3>
        {asset.transcript ? (
          <div className="transcript">{asset.transcript}</div>
        ) : (
          <p className="muted">
            {asset.content_kind === 'visual' ? '纯画面视频，未做转写解析。' : '没有取到转写文本（作品可能已不可访问）。'}
          </p>
        )}
      </section>

      {asset.distill && (
        <section className="detail__section">
          <h3>蒸馏结果</h3>
          <MarkdownView markdown={asset.distill} />
        </section>
      )}

      <section className="detail__section">
        <h3>标签与笔记</h3>
        <div className="detail__tags">
          <label className="field">
            标签（逗号分隔）
            <input value={tagInput} onChange={(e) => setTagInput(e.target.value)} placeholder="科技, 决策" />
          </label>
          <button type="button" className="btn" onClick={() => void saveTags()} disabled={busy}>
            保存标签
          </button>
        </div>
        <label className="field">
          笔记
          <textarea rows={5} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="记下你的想法，会写进 Markdown 的「笔记」段" />
        </label>
        <button type="button" className="btn btn--primary" onClick={() => void saveNotes()} disabled={busy}>
          保存笔记
        </button>
      </section>

      <section className="detail__section">
        <h3>蒸馏</h3>
        <p className="muted">把转写交给仓颉 / 女娲 skill 或自定义提示词，由 Claude Code / Codex 处理，结果回填到上方。</p>
        <div className="detail__distill">
          <label className="field">
            方式
            <select value={skill} onChange={(e) => setSkill(e.target.value as DistillRequest['skill'])}>
              {SKILL_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field field--grow">
            参数（JSON，{needs}）
            <textarea rows={2} value={paramsText} onChange={(e) => setParamsText(e.target.value)} />
          </label>
          <button type="button" className="btn btn--primary" onClick={() => void runDistill()} disabled={busy || !asset.transcript}>
            开始蒸馏
          </button>
        </div>
      </section>
    </article>
  )
}
