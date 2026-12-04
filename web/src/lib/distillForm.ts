import type { Level, SkillName } from '../api/types'
import { LEVEL_LABELS } from './format'

export interface DistillFormState {
  skill: Exclude<SkillName, 'none'>
  agent: string
  focus: string
  maxUnits: string
  subject: string
  prompt: string
}

export const EMPTY_DISTILL_FORM: DistillFormState = {
  skill: 'cangjie',
  agent: '',
  focus: '',
  maxUnits: '',
  subject: '',
  prompt: '',
}

/** 把结构化表单转成后端 params；返回 errors 表示校验失败。 */
export function buildParams(
  value: DistillFormState,
): { params: Record<string, unknown>; errors: Partial<Record<keyof DistillFormState, string>> } {
  const errors: Partial<Record<keyof DistillFormState, string>> = {}
  const params: Record<string, unknown> = {}
  if (value.skill === 'cangjie') {
    if (value.focus.trim()) params.focus = value.focus.trim()
    if (value.maxUnits.trim()) {
      const n = Number(value.maxUnits)
      if (!Number.isInteger(n) || n < 1 || n > 12) errors.maxUnits = '要点条数要填 1 到 12 的整数'
      else params.max_units = n
    }
  } else if (value.skill === 'nuwa') {
    if (!value.subject.trim()) errors.subject = '女娲需要知道提炼谁：填人物或主题名'
    else params.subject = value.subject.trim()
    if (value.focus.trim()) params.focus = value.focus.trim()
  } else if (!value.prompt.trim()) {
    errors.prompt = '自定义提示词不能为空'
  } else {
    params.prompt = value.prompt.trim()
  }
  return { params, errors }
}

export function formFromSettings(skill: SkillName, params: Record<string, unknown>, agent: string): DistillFormState {
  const safeSkill: Exclude<SkillName, 'none'> = skill === 'none' || skill === undefined ? 'cangjie' : skill
  return {
    skill: safeSkill,
    agent,
    focus: String(params.focus ?? ''),
    maxUnits: params.max_units === undefined ? '' : String(params.max_units),
    subject: String(params.subject ?? ''),
    prompt: String(params.prompt ?? ''),
  }
}

export function describeLevel(level: Level): string {
  return LEVEL_LABELS[level]
}
