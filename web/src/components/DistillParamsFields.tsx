import type { SkillName } from '../api/types'
import type { DistillFormState } from '../lib/distillForm'

interface Props {
  value: DistillFormState
  onChange: (next: DistillFormState) => void
  agents: string[]
  agentsInstalled: Record<string, boolean>
  errors?: Partial<Record<keyof DistillFormState, string>>
  /** 紧凑模式用于设置页（默认蒸馏步骤），宽松模式用于详情页 */
  compact?: boolean
}

export function DistillParamsFields({ value, onChange, agents, agentsInstalled, errors = {}, compact = false }: Props) {
  const set = <K extends keyof DistillFormState>(key: K, next: DistillFormState[K]) => onChange({ ...value, [key]: next })
  const options: Exclude<SkillName, 'none'>[] = ['cangjie', 'nuwa', 'agent']
  const skillLabels: Record<string, string> = {
    cangjie: '仓颉 · 蒸馏方法论',
    nuwa: '女娲 · 提炼思维框架',
    agent: '自定义提示词',
  }
  return (
    <div className={compact ? 'distill-form distill-form--compact' : 'distill-form'}>
      <label className="field">
        方式
        <select value={value.skill} onChange={(e) => set('skill', e.target.value as DistillFormState['skill'])} aria-invalid={!!errors.skill}>
          {options.map((o) => (
            <option key={o} value={o}>
              {skillLabels[o]}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        交给哪个 AI 助手
        <select value={value.agent} onChange={(e) => set('agent', e.target.value)}>
          {agents.map((name) => (
            <option key={name} value={name}>
              {name}
              {agentsInstalled[name] === false ? '（未检测到）' : ''}
            </option>
          ))}
        </select>
      </label>
      {value.skill === 'cangjie' && (
        <>
          <label className="field field--grow">
            关注点（可选）
            <input value={value.focus} onChange={(e) => set('focus', e.target.value)} placeholder="例如：决策框架、谈判技巧" />
          </label>
          <label className="field">
            最多要点条数（可选）
            <input
              type="number"
              min={1}
              max={12}
              value={value.maxUnits}
              onChange={(e) => set('maxUnits', e.target.value)}
              placeholder="按视频长度自动"
              aria-invalid={!!errors.maxUnits}
              aria-describedby={errors.maxUnits ? 'distill-maxunits-error' : undefined}
            />
          </label>
          {errors.maxUnits && (
            <span id="distill-maxunits-error" className="field__error">
              {errors.maxUnits}
            </span>
          )}
        </>
      )}
      {value.skill === 'nuwa' && (
        <>
          <label className="field field--grow">
            人物或主题
            <input
              value={value.subject}
              onChange={(e) => set('subject', e.target.value)}
              placeholder="留空则按视频作者提炼"
              aria-invalid={!!errors.subject}
              aria-describedby={errors.subject ? 'distill-subject-error' : undefined}
            />
          </label>
          {errors.subject && (
            <span id="distill-subject-error" className="field__error">
              {errors.subject}
            </span>
          )}
          <label className="field">
            关注维度（可选）
            <input value={value.focus} onChange={(e) => set('focus', e.target.value)} placeholder="例如：决策方式" />
          </label>
        </>
      )}
      {value.skill === 'agent' && (
        <>
          <label className="field field--grow">
            你想让 AI 做什么
            <textarea
              rows={compact ? 2 : 3}
              value={value.prompt}
              onChange={(e) => set('prompt', e.target.value)}
              placeholder="例如：总结三个要点，并提炼可执行的方法"
              aria-invalid={!!errors.prompt}
              aria-describedby={errors.prompt ? 'distill-prompt-error' : undefined}
            />
          </label>
          {errors.prompt && (
            <span id="distill-prompt-error" className="field__error">
              {errors.prompt}
            </span>
          )}
        </>
      )}
      {!compact && agentsInstalled[value.agent] === false && (
        <p className="field__error">本机没有检测到 {value.agent} 命令，蒸馏会失败；请先安装或在设置里改命令。</p>
      )}
    </div>
  )
}
