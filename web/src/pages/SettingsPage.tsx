import { useEffect, useMemo, useState } from 'react'
import type { Level, Settings, SettingsResponse, TriggerLevel } from '../api/types'
import { api, ApiError } from '../api/client'
import { ErrorState, Spinner, Toast, type NoticeTone } from '../components/States'
import { DistillParamsFields } from '../components/DistillParamsFields'
import { buildParams, formFromSettings, type DistillFormState } from '../lib/distillForm'
import { LEVEL_LABELS, LEVEL_OPTIONS, describeError } from '../lib/format'

type FieldErrors = Record<string, string>

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}


export function SettingsPage() {
  const [meta, setMeta] = useState<SettingsResponse | null>(null)
  const [draft, setDraft] = useState<Settings | null>(null)
  const [distillForm, setDistillForm] = useState<DistillFormState>(formFromSettings('none', {}, 'claude'))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [notice, setNotice] = useState<{ tone: NoticeTone; text: string } | null>(null)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [dataDir, setDataDir] = useState('')
  const [prefixError, setPrefixError] = useState('')

  const apply = (res: SettingsResponse) => {
    setMeta(res)
    setDraft(clone(res.settings))
    setDistillForm(formFromSettings(res.settings.pipeline.distill.skill, res.settings.pipeline.distill.params, res.settings.pipeline.distill.agent))
  }

  useEffect(() => {
    api
      .getSettings()
      .then(apply)
      .then(() => api.status())
      .then((s) => setDataDir(s.data_dir))
      .catch((err: Error) => setError(describeError(err.message)))
      .finally(() => setLoading(false))
  }, [])

  const dirty = useMemo(() => {
    if (!draft || !meta) return false
    const current = JSON.stringify({ ...draft, pipeline: { ...draft.pipeline, distill: { ...draft.pipeline.distill, agent: distillForm.agent } } })
    const saved = JSON.stringify(meta.settings)
    return current !== saved
  }, [draft, meta, distillForm.agent])

  if (loading && !meta) return <Spinner label="正在加载设置" />
  if (error) return <ErrorState message={error} />
  if (!draft || !meta) return null

  const flash = (tone: NoticeTone, text: string) => {
    setNotice({ tone, text })
    if (tone === 'ok') window.setTimeout(() => setNotice(null), 4000)
  }

  const update = <K extends keyof Settings>(key: K, value: Settings[K]) => {
    setDraft((d) => (d ? { ...d, [key]: value } : d))
    setFieldErrors((e) => {
      const next = { ...e }
      delete next[String(key)]
      return next
    })
  }
  const updateTriggers = (changes: Partial<Settings['triggers']>) => update('triggers', { ...draft!.triggers, ...changes })
  const updatePipeline = (changes: Partial<Settings['pipeline']>) => update('pipeline', { ...draft!.pipeline, ...changes })

  const validate = (): boolean => {
    const errors: FieldErrors = {}
    const t = draft!.triggers
    if (t.poll_page_size < 1 || t.poll_page_size > 30) errors.poll_page_size = '每次检查条数要在 1 到 30 之间'
    if (t.comment_lookback_hours < 1 || t.comment_lookback_hours > 720) errors.comment_lookback_hours = '评论回看要在 1 到 720 小时之间'
    if (draft!.poll_interval_minutes < 0.5) errors.poll_interval_minutes = '检查间隔不能小于 0.5 分钟'
    const prefixes = t.levels.map((l) => l.prefix.trim().toLowerCase())
    if (new Set(prefixes).size !== prefixes.length) errors.levels = '同一个前缀不能对应两个层级'
    if (t.levels.some((l) => !l.prefix.trim())) errors.levels = '前缀不能为空'
    if (draft!.pipeline.classify.min_spoken_chars < 0) errors.min_spoken_chars = '阈值不能为负数'
    if (draft!.agents.timeout_seconds < 10) errors.timeout_seconds = '超时不能少于 10 秒'
    if (draft!.pipeline.notify.provider === 'wecom' && !draft!.pipeline.notify.webhook.trim()) errors.webhook = '选择企微通知后必须填写 webhook'
    if (d.skill !== 'none') {
      const { errors: distillErrors } = buildParams(distillForm)
      if (Object.keys(distillErrors).length) errors.distill = '默认蒸馏参数不完整：' + Object.values(distillErrors)[0]
    }
    setFieldErrors(errors)
    setPrefixError(errors.levels ?? '')
    if (Object.keys(errors).length) {
      const first = document.querySelector<HTMLElement>('[aria-invalid="true"], .field__error')
      first?.scrollIntoView({ block: 'center', behavior: 'smooth' })
      first?.focus()
      flash('err', '请先修正标红的输入')
      return false
    }
    return true
  }

  const save = async () => {
    if (!validate()) return
    const { params } = d.skill === 'none' ? { params: draft.pipeline.distill.params } : buildParams(distillForm)
    const next: Settings = {
      ...draft,
      triggers: { ...draft.triggers, levels: draft.triggers.levels.map((l) => ({ ...l, prefix: l.prefix.trim(), label: l.label.trim() })) },
      pipeline: {
        ...draft.pipeline,
        distill: { ...draft.pipeline.distill, skill: distillForm.skill, agent: distillForm.agent, params },
      },
    }
    setSaving(true)
    try {
      const res = await api.updateSettings(next)
      apply(res)
      flash('ok', '设置已保存，CLI 路径与 AI 命令立刻生效，无需重启')
    } catch (err) {
      flash('err', `保存失败：${describeError(err instanceof ApiError ? err.message : (err as Error).message)}`)
    } finally {
      setSaving(false)
    }
  }

  const testNotify = async () => {
    setTesting(true)
    try {
      const result = await api.testNotify()
      flash(result.ok ? 'ok' : 'err', result.ok ? '测试通知已发送，请在企微查看' : `未送达：${result.detail}`)
    } catch (err) {
      flash('err', describeError((err as Error).message))
    } finally {
      setTesting(false)
    }
  }

  const copyPath = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      flash('ok', '已复制路径')
    } catch {
      flash('err', '复制失败')
    }
  }

  const t = draft.triggers
  const d = draft.pipeline.distill
  const notify = draft.pipeline.notify
  const err = (key: string) => fieldErrors[key] && <span className="field__error">{fieldErrors[key]}</span>

  return (
    <div className="page page--settings">
      <header className="page__header">
        <h1>设置</h1>
        <span className="muted">{dirty ? '有未保存的修改' : '所有修改已保存'}</span>
      </header>
      {notice && <Toast message={notice.text} tone={notice.tone} />}

      <section className="panel">
        <h2>触发方式</h2>
        <p className="muted">在抖音做出动作就会触发采集。评论触发按前缀判断层级，前缀后面的文字作为提示词；所有层级都会自动落成 Markdown。</p>
        <div className="checks">
          <label className="check"><input type="checkbox" checked={t.favorite} onChange={(e) => updateTriggers({ favorite: e.target.checked })} /> 收藏</label>
          <label className="check"><input type="checkbox" checked={t.like} onChange={(e) => updateTriggers({ like: e.target.checked })} /> 点赞</label>
          <label className="check"><input type="checkbox" checked={t.comment} onChange={(e) => updateTriggers({ comment: e.target.checked })} /> 评论</label>
        </div>
        <div className="grid">
          <label className="field">
            收藏默认层级
            <select value={t.favorite_level} onChange={(e) => updateTriggers({ favorite_level: e.target.value as Level })}>
              {LEVEL_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </label>
          <label className="field">
            点赞默认层级
            <select value={t.like_level} onChange={(e) => updateTriggers({ like_level: e.target.value as Level })}>
              {LEVEL_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </label>
          <label className="field">
            评论回看（小时）
            <input type="number" min={1} max={720} value={t.comment_lookback_hours} aria-invalid={!!fieldErrors.comment_lookback_hours} onChange={(e) => updateTriggers({ comment_lookback_hours: Number(e.target.value) })} />
            {err('comment_lookback_hours')}
          </label>
          <label className="field">
            每次检查条数（1–30）
            <input type="number" min={1} max={30} value={t.poll_page_size} aria-invalid={!!fieldErrors.poll_page_size} onChange={(e) => updateTriggers({ poll_page_size: Number(e.target.value) })} />
            {err('poll_page_size')}
          </label>
        </div>

        <h3 className="panel__sub">评论前缀 → 处理层级</h3>
        <p className="muted">例如评论「jx 帮我总结三个要点」= 解析层级 + 提示词；「bc #方法论 存着」= 保存层级，# 后面的词进标签，其余进笔记。英文前缀后面要跟空格、标点或汉字，避免误触发。</p>
        <div className="levels" role="table" aria-label="评论前缀与层级">
          <div className="levels__row levels__row--head" role="row">
            <span role="columnheader">前缀</span>
            <span role="columnheader">层级</span>
            <span role="columnheader">说明</span>
            <span role="columnheader">
              <span className="visually-hidden">操作</span>
            </span>
          </div>
          {t.levels.map((item, index) => (
            <div className="levels__row" role="row" key={index}>
              <label className="field levels__prefix">
                <span className="visually-hidden">第 {index + 1} 个前缀</span>
                <input
                  aria-label={`第 ${index + 1} 个前缀`}
                  value={item.prefix}
                  aria-invalid={!!prefixError}
                  onChange={(e) => {
                    const levels = t.levels.map((l, i) => (i === index ? { ...l, prefix: e.target.value, label: LEVEL_LABELS[l.level] } : l))
                    updateTriggers({ levels })
                  }}
                />
              </label>
              <label className="field">
                <span className="visually-hidden">第 {index + 1} 个层级</span>
                <select
                  value={item.level}
                  aria-label={`前缀 ${item.prefix} 的层级`}
                  onChange={(e) => {
                    const level = e.target.value as Level
                    const levels = t.levels.map((l, i) => (i === index ? { ...l, level, label: LEVEL_LABELS[level] } : l))
                    updateTriggers({ levels })
                  }}
                >
                  {LEVEL_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </label>
              <span className="muted levels__hint" role="cell">{LEVEL_OPTIONS.find((o) => o.value === item.level)?.hint}</span>
              <button
                type="button"
                className="link"
                aria-label={`删除前缀 ${item.prefix}`}
                disabled={t.levels.length <= 1}
                onClick={() => updateTriggers({ levels: t.levels.filter((_, i) => i !== index) })}
              >
                删除
              </button>
            </div>
          ))}
          <div className="levels__row levels__row--add">
            <button
              type="button"
              className="btn"
              onClick={() => updateTriggers({ levels: [...t.levels, { prefix: '', level: 'parse', label: '解析' } satisfies TriggerLevel] })}
            >
              添加前缀
            </button>
            {prefixError && <span className="field__error">{prefixError}</span>}
          </div>
        </div>
      </section>

      <section className="panel">
        <h2>自动检查</h2>
        <div className="grid">
          <label className="field">
            检查间隔（分钟）
            <input type="number" min={0.5} step={0.5} value={draft.poll_interval_minutes} aria-invalid={!!fieldErrors.poll_interval_minutes} onChange={(e) => update('poll_interval_minutes', Number(e.target.value))} />
            {err('poll_interval_minutes')}
          </label>
          <label className="check"><input type="checkbox" checked={draft.poll_on_startup} onChange={(e) => update('poll_on_startup', e.target.checked)} /> 启动时先检查一次</label>
        </div>
      </section>

      <section className="panel">
        <h2>默认蒸馏</h2>
        <p className="muted">解析层级判定为"内容视频"且字数够时、蒸馏层级没带提示词时，用这里的设置。选择"不蒸馏"则只有带提示词的评论才会调用 AI。</p>
        <div className="grid">
          <label className="field">
            默认方式
            <select
              value={d.skill}
              onChange={(e) => {
                const skill = e.target.value as Settings['pipeline']['distill']['skill']
                updatePipeline({ distill: { ...d, skill } })
                if (skill !== 'none') setDistillForm({ ...distillForm, skill })
              }}
            >
              <option value="none">不蒸馏</option>
              {LEVEL_OPTIONS.length && ['cangjie', 'nuwa', 'agent'].map((s) => (
                <option key={s} value={s}>{s === 'cangjie' ? '仓颉 · 蒸馏方法论' : s === 'nuwa' ? '女娲 · 提炼思维框架' : '自定义提示词'}</option>
              ))}
            </select>
          </label>
          <label className="field">
            解析层级：口播至少多少字才值得蒸馏
            <input type="number" min={0} value={d.min_spoken_chars} onChange={(e) => updatePipeline({ distill: { ...d, min_spoken_chars: Number(e.target.value) } })} />
          </label>
          <label className="check"><input type="checkbox" checked={draft.pipeline.structure.enabled} onChange={(e) => updatePipeline({ structure: { enabled: e.target.checked } })} /> 自动落成 Markdown</label>
        </div>
        {d.skill !== 'none' && (
          <>
            <DistillParamsFields
              value={distillForm}
              onChange={setDistillForm}
              agents={meta.agents}
              agentsInstalled={meta.agents_installed}
              compact
            />
            {fieldErrors.distill && <span className="field__error">{fieldErrors.distill}</span>}
            <p className="muted">仓颉 SKILL.md {meta.skills.cangjie ? '已找到' : '未找到'} · 女娲 SKILL.md {meta.skills.nuwa ? '已找到' : '未找到'}（路径在下方高级设置）</p>
          </>
        )}
      </section>

      <details className="panel panel--details">
        <summary>高级设置：分类、AI 命令、SKILL 路径、抖音 CLI</summary>
        <div className="grid">
          <label className="field">
            分类策略
            <select value={draft.pipeline.classify.strategy} onChange={(e) => updatePipeline({ classify: { ...draft.pipeline.classify, strategy: e.target.value as 'heuristic' | 'none' } })}>
              <option value="heuristic">启发式（按口播字数）</option>
              <option value="none">不分类（全部按内容处理）</option>
            </select>
          </label>
          <label className="field">
            纯画面阈值（口播字数）
            <input type="number" min={0} value={draft.pipeline.classify.min_spoken_chars} aria-invalid={!!fieldErrors.min_spoken_chars} onChange={(e) => updatePipeline({ classify: { ...draft.pipeline.classify, min_spoken_chars: Number(e.target.value) } })} />
            {err('min_spoken_chars')}
          </label>
        </div>
        {Object.entries(draft.agents.commands).map(([name, argv]) => (
          <label key={name} className="field field--grow">
            {name} 命令（{meta.agents_installed[name] ? '已检测到' : '未检测到'}；提示词经标准输入传入，{'{output}'} 替换为结果文件）
            <input
              value={argv.join(' ')}
              onChange={(e) => {
                const parts = e.target.value.trim().split(/\s+/).filter(Boolean)
                update('agents', { ...draft.agents, commands: { ...draft.agents.commands, [name]: parts } })
              }}
            />
          </label>
        ))}
        <div className="grid">
          <label className="field">
            AI 超时（秒）
            <input type="number" min={10} value={draft.agents.timeout_seconds} aria-invalid={!!fieldErrors.timeout_seconds} onChange={(e) => update('agents', { ...draft.agents, timeout_seconds: Number(e.target.value) })} />
            {err('timeout_seconds')}
          </label>
          <label className="field">
            送给 AI 的最大字符数
            <input type="number" min={5000} step={1000} value={draft.agents.max_prompt_chars} onChange={(e) => update('agents', { ...draft.agents, max_prompt_chars: Number(e.target.value) })} />
          </label>
        </div>
        <div className="grid">
          <label className="field field--grow">
            仓颉 SKILL.md 路径
            <input value={draft.skills.cangjie_path} onChange={(e) => update('skills', { ...draft.skills, cangjie_path: e.target.value })} />
          </label>
          <label className="field field--grow">
            女娲 SKILL.md 路径
            <input value={draft.skills.nuwa_path} onChange={(e) => update('skills', { ...draft.skills, nuwa_path: e.target.value })} />
          </label>
        </div>
        <div className="grid">
          <label className="field field--grow">
            抖音 CLI 可执行文件（留空自动探测）
            <input value={draft.cli_path} onChange={(e) => update('cli_path', e.target.value)} placeholder="留空自动探测" />
          </label>
          <p className="field">
            实际使用
            <span className="mono">{meta.cli_path_resolved}</span>
            <span className={meta.cli_available ? 'ok' : 'err'}>{meta.cli_available ? '可用' : '未找到'}</span>
          </p>
        </div>
        <p className="field">
          数据目录（Markdown、数据库、设置都在这里）
          <span className="mono">{dataDir}</span>
          <button type="button" className="link" onClick={() => void copyPath(dataDir)}>复制路径</button>
        </p>
      </details>

      <section className="panel">
        <h2>企业微信通知</h2>
        <p className="muted">群机器人 webhook，在群设置里添加"群机器人"即可拿到。未配置时不发送任何消息。</p>
        <div className="grid">
          <label className="field">
            通道
            <select value={notify.provider} onChange={(e) => updatePipeline({ notify: { ...notify, provider: e.target.value as 'none' | 'wecom' } })}>
              <option value="none">关闭</option>
              <option value="wecom">企业微信群机器人</option>
            </select>
          </label>
          <label className="field field--grow">
            webhook
            <input type="password" value={notify.webhook} aria-invalid={!!fieldErrors.webhook} onChange={(e) => updatePipeline({ notify: { ...notify, webhook: e.target.value } })} placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…" autoComplete="off" />
            {err('webhook')}
          </label>
          <label className="check"><input type="checkbox" checked={notify.on_new_asset} onChange={(e) => updatePipeline({ notify: { ...notify, on_new_asset: e.target.checked } })} /> 新资产入库时通知</label>
          <label className="check"><input type="checkbox" checked={notify.on_job_failed} onChange={(e) => updatePipeline({ notify: { ...notify, on_job_failed: e.target.checked } })} /> 任务失败时通知</label>
          <button type="button" className="btn" onClick={() => void testNotify()} disabled={testing || dirty || notify.provider === 'none' || !notify.webhook} title={dirty ? '先保存再测试（测试用的是已保存的配置）' : undefined}>
            {testing ? '发送中…' : '发送测试通知'}
          </button>
          {dirty && <span className="muted">测试用的是已保存的配置，请先保存</span>}
        </div>
      </section>

      <div className={`savebar ${dirty ? 'savebar--visible' : ''}`}>
        <span>{dirty ? '有未保存的修改' : ''}</span>
        <div className="savebar__actions">
          <button type="button" className="btn" disabled={!dirty || saving} onClick={() => { apply(meta); setFieldErrors({}); setPrefixError('') }}>
            放弃修改
          </button>
          <button type="button" className="btn btn--primary" onClick={() => void save()} disabled={saving || !dirty}>
            {saving ? '保存中…' : '保存设置'}
          </button>
        </div>
      </div>
    </div>
  )
}
