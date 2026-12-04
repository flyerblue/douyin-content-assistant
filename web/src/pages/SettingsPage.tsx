import { useEffect, useMemo, useState } from 'react'
import type { Settings, SettingsResponse } from '../api/types'
import { api, ApiError } from '../api/client'
import { ErrorState, Spinner } from '../components/States'

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export function SettingsPage() {
  const [meta, setMeta] = useState<SettingsResponse | null>(null)
  const [draft, setDraft] = useState<Settings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null)
  const [prefixesText, setPrefixesText] = useState('')
  const [paramsText, setParamsText] = useState('{}')
  const [commandsText, setCommandsText] = useState<Record<string, string>>({})

  useEffect(() => {
    api
      .getSettings()
      .then((res) => {
        setMeta(res)
        setDraft(clone(res.settings))
        setPrefixesText(res.settings.triggers.comment_prefixes.join(', '))
        setParamsText(JSON.stringify(res.settings.pipeline.distill.params, null, 2))
        setCommandsText(Object.fromEntries(Object.entries(res.settings.agents.commands).map(([k, v]) => [k, v.join(' ')])))
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false))
  }, [])

  const dirty = useMemo(() => {
    if (!draft || !meta) return false
    return JSON.stringify(draft) !== JSON.stringify(meta.settings) || prefixesText !== meta.settings.triggers.comment_prefixes.join(', ')
      || paramsText !== JSON.stringify(meta.settings.pipeline.distill.params, null, 2)
      || JSON.stringify(commandsText) !== JSON.stringify(Object.fromEntries(Object.entries(meta.settings.agents.commands).map(([k, v]) => [k, v.join(' ')])))
  }, [draft, meta, prefixesText, paramsText, commandsText])

  if (loading && !meta) return <Spinner label="正在加载设置" />
  if (error) return <ErrorState message={error} />
  if (!draft || !meta) return null

  const flash = (tone: 'ok' | 'err', text: string) => {
    setNotice({ tone, text })
    if (tone === 'ok') window.setTimeout(() => setNotice(null), 4000)
  }

  const update = <K extends keyof Settings>(key: K, value: Settings[K]) => setDraft((d) => (d ? { ...d, [key]: value } : d))
  const updateTriggers = (changes: Partial<Settings['triggers']>) =>
    update('triggers', { ...draft!.triggers, ...changes })
  const updatePipeline = (changes: Partial<Settings['pipeline']>) =>
    update('pipeline', { ...draft!.pipeline, ...changes })
  const updateDistill = (changes: Partial<Settings['pipeline']['distill']>) =>
    updatePipeline({ distill: { ...draft!.pipeline.distill, ...changes } })
  const updateNotify = (changes: Partial<Settings['pipeline']['notify']>) =>
    updatePipeline({ notify: { ...draft!.pipeline.notify, ...changes } })

  const save = async () => {
    const prefixes = prefixesText.split(/[,，]/).map((p) => p.trim()).filter(Boolean)
    let params: Record<string, unknown>
    try {
      params = paramsText.trim() ? (JSON.parse(paramsText) as Record<string, unknown>) : {}
    } catch {
      flash('err', '蒸馏参数不是合法 JSON')
      return
    }
    if (draft.pipeline.distill.skill === 'nuwa' && !String(params.subject ?? '').trim()) {
      flash('err', '女娲蒸馏需要在参数里给出 subject（人物或主题）')
      return
    }
    const commands = Object.fromEntries(
      Object.entries(commandsText).map(([name, text]) => [name, text.trim().split(/\s+/).filter(Boolean)]),
    )
    const next: Settings = {
      ...draft,
      triggers: { ...draft.triggers, comment_prefixes: prefixes },
      pipeline: { ...draft.pipeline, distill: { ...draft.pipeline.distill, params } },
      agents: { ...draft.agents, commands },
    }
    setSaving(true)
    try {
      const res = await api.updateSettings(next)
      setMeta(res)
      setDraft(clone(res.settings))
      setPrefixesText(res.settings.triggers.comment_prefixes.join(', '))
      setParamsText(JSON.stringify(res.settings.pipeline.distill.params, null, 2))
      flash('ok', '设置已保存，下次轮询与任务即按新设置执行')
    } catch (err) {
      flash('err', `保存失败：${err instanceof ApiError ? err.message : (err as Error).message}`)
    } finally {
      setSaving(false)
    }
  }

  const testNotify = async () => {
    try {
      const result = await api.testNotify()
      flash(result.ok ? 'ok' : 'err', result.ok ? '测试通知已发送，请在企微查看' : `未送达：${result.detail}`)
    } catch (err) {
      flash('err', (err as Error).message)
    }
  }

  return (
    <div className="page page--settings">
      <header className="page__header">
        <h1>设置</h1>
        <div className="page__tools">
          {dirty && <span className="muted">有未保存的修改</span>}
          <button type="button" className="btn btn--primary" onClick={() => void save()} disabled={saving || !dirty}>
            {saving ? '保存中…' : '保存设置'}
          </button>
        </div>
      </header>
      {notice && (
        <p className={`notice notice--${notice.tone}`} role="status" aria-live="polite">
          {notice.text}
        </p>
      )}

      <section className="panel">
        <h2>触发来源</h2>
        <p className="muted">在抖音里做出以下动作即触发采集。评论触发按前缀识别；agent 前缀后面跟的内容会作为提示词交给 agent。</p>
        <div className="checks">
          <label className="check"><input type="checkbox" checked={draft.triggers.favorite} onChange={(e) => updateTriggers({ favorite: e.target.checked })} /> 收藏（默认）</label>
          <label className="check"><input type="checkbox" checked={draft.triggers.like} onChange={(e) => updateTriggers({ like: e.target.checked })} /> 点赞</label>
          <label className="check"><input type="checkbox" checked={draft.triggers.comment} onChange={(e) => updateTriggers({ comment: e.target.checked })} /> 评论</label>
        </div>
        <div className="grid">
          <label className="field field--grow">
            评论触发前缀（逗号分隔）
            <input value={prefixesText} onChange={(e) => setPrefixesText(e.target.value)} />
          </label>
          <label className="field">
            agent 前缀
            <input value={draft.triggers.agent_prefix} onChange={(e) => updateTriggers({ agent_prefix: e.target.value })} />
          </label>
          <label className="field">
            评论回看（小时）
            <input type="number" min={1} value={draft.triggers.comment_lookback_hours} onChange={(e) => updateTriggers({ comment_lookback_hours: Number(e.target.value) })} />
          </label>
          <label className="field">
            每次检查条数（1–30）
            <input type="number" min={1} max={30} value={draft.triggers.poll_page_size} onChange={(e) => updateTriggers({ poll_page_size: Number(e.target.value) })} />
          </label>
        </div>
      </section>

      <section className="panel">
        <h2>轮询与分类</h2>
        <div className="grid">
          <label className="field">
            检查间隔（分钟）
            <input type="number" min={0.5} step={0.5} value={draft.poll_interval_minutes} onChange={(e) => update('poll_interval_minutes', Number(e.target.value))} />
          </label>
          <label className="check"><input type="checkbox" checked={draft.poll_on_startup} onChange={(e) => update('poll_on_startup', e.target.checked)} /> 启动时先检查一次</label>
          <label className="field">
            分类策略
            <select value={draft.pipeline.classify.strategy} onChange={(e) => updatePipeline({ classify: { ...draft.pipeline.classify, strategy: e.target.value as 'heuristic' | 'none' } })}>
              <option value="heuristic">启发式（按口播字数）</option>
              <option value="none">不分类</option>
            </select>
          </label>
          <label className="field">
            纯画面阈值（口播字数）
            <input type="number" min={0} value={draft.pipeline.classify.min_spoken_chars} onChange={(e) => updatePipeline({ classify: { ...draft.pipeline.classify, min_spoken_chars: Number(e.target.value) } })} />
          </label>
          <label className="check"><input type="checkbox" checked={draft.pipeline.structure.enabled} onChange={(e) => updatePipeline({ structure: { enabled: e.target.checked } })} /> 内容视频结构化为 Markdown</label>
        </div>
      </section>

      <section className="panel">
        <h2>蒸馏（仓颉 / 女娲 / 自定义）</h2>
        <p className="muted">内容视频入管线后默认执行的蒸馏步骤；评论「jx 提示词」触发时总是走自定义提示词。</p>
        <div className="grid">
          <label className="field">
            步骤
            <select value={draft.pipeline.distill.skill} onChange={(e) => updateDistill({ skill: e.target.value as Settings['pipeline']['distill']['skill'] })}>
              <option value="none">不蒸馏</option>
              <option value="cangjie">仓颉 · 蒸馏方法论</option>
              <option value="nuwa">女娲 · 提炼思维框架</option>
              <option value="agent">自定义提示词</option>
            </select>
          </label>
          <label className="field">
            交给哪个 agent
            <select value={draft.pipeline.distill.agent} onChange={(e) => updateDistill({ agent: e.target.value })}>
              {meta.agents.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </select>
          </label>
          <label className="field field--grow">
            参数（JSON；女娲需 subject，自定义需 prompt）
            <textarea rows={3} value={paramsText} onChange={(e) => setParamsText(e.target.value)} />
          </label>
        </div>
        <div className="grid">
          {Object.entries(commandsText).map(([name, text]) => (
            <label key={name} className="field field--grow">
              {name} 命令（提示词经 stdin 传入）
              <input value={text} onChange={(e) => setCommandsText({ ...commandsText, [name]: e.target.value })} />
            </label>
          ))}
          <label className="field">
            agent 超时（秒）
            <input type="number" min={10} value={draft.agents.timeout_seconds} onChange={(e) => update('agents', { ...draft.agents, timeout_seconds: Number(e.target.value) })} />
          </label>
        </div>
        <div className="grid">
          <label className="field field--grow">
            仓颉 SKILL.md 路径 {meta.skills.cangjie ? <span className="ok">已找到</span> : <span className="err">未找到</span>}
            <input value={draft.skills.cangjie_path} onChange={(e) => update('skills', { ...draft.skills, cangjie_path: e.target.value })} />
          </label>
          <label className="field field--grow">
            女娲 SKILL.md 路径 {meta.skills.nuwa ? <span className="ok">已找到</span> : <span className="err">未找到</span>}
            <input value={draft.skills.nuwa_path} onChange={(e) => update('skills', { ...draft.skills, nuwa_path: e.target.value })} />
          </label>
        </div>
      </section>

      <section className="panel">
        <h2>抖音开放 CLI</h2>
        <div className="grid">
          <label className="field field--grow">
            可执行文件路径 {meta.cli_available ? <span className="ok">可用</span> : <span className="err">未找到</span>}
            <input value={draft.cli_path} onChange={(e) => update('cli_path', e.target.value)} placeholder="留空自动探测" />
          </label>
          <p className="field">
            实际使用
            <span className="mono">{meta.cli_path_resolved}</span>
          </p>
        </div>
      </section>

      <section className="panel">
        <h2>企业微信通知</h2>
        <p className="muted">群机器人 webhook（https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…）。未配置时不发送任何消息。</p>
        <div className="grid">
          <label className="field">
            通道
            <select value={draft.pipeline.notify.provider} onChange={(e) => updateNotify({ provider: e.target.value as 'none' | 'wecom' })}>
              <option value="none">关闭</option>
              <option value="wecom">企业微信群机器人</option>
            </select>
          </label>
          <label className="field field--grow">
            webhook
            <input type="password" value={draft.pipeline.notify.webhook} onChange={(e) => updateNotify({ webhook: e.target.value })} placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…" autoComplete="off" />
          </label>
          <label className="check"><input type="checkbox" checked={draft.pipeline.notify.on_new_asset} onChange={(e) => updateNotify({ on_new_asset: e.target.checked })} /> 新资产入库时通知</label>
          <button type="button" className="btn" onClick={() => void testNotify()} disabled={draft.pipeline.notify.provider === 'none' || !draft.pipeline.notify.webhook}>
            发送测试通知
          </button>
        </div>
      </section>
    </div>
  )
}
