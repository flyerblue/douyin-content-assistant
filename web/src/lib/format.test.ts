import { describe, expect, it } from 'vitest'
import { displayTitle, formatCount, formatDateTime, formatDuration, STATUS_LABELS } from './format'

describe('format helpers', () => {
  it('formats timestamps and falls back to a dash', () => {
    expect(formatDateTime(new Date(2026, 11, 4, 19, 30).getTime())).toBe('2026-12-04 19:30')
    expect(formatDateTime(null)).toBe('—')
  })

  it('formats durations in seconds and minutes', () => {
    expect(formatDuration(1000, 14500)).toBe('14 秒')
    expect(formatDuration(0, 125_000)).toBe('2 分 5 秒')
    expect(formatDuration(null, 100)).toBe('—')
    expect(formatDuration(200, 100)).toBe('—')
  })

  it('formats large counts in 万 and keeps small ones plain', () => {
    expect(formatCount(9999)).toBe('9999')
    expect(formatCount(171_244)).toBe('17.1 万')
    expect(formatCount(undefined)).toBe('—')
  })

  it('falls back to the video id when the title is blank', () => {
    expect(displayTitle('  ', '123')).toBe('未命名作品 123')
    expect(displayTitle('标题', '123')).toBe('标题')
  })

  it('has labels for every status', () => {
    expect(Object.keys(STATUS_LABELS).sort()).toEqual(['archived', 'inbox', 'read'])
  })
})
