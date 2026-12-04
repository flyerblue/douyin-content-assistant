import { describe, expect, it } from 'vitest'
import { buildHash, navigate, parseHash } from './router'

describe('hash router', () => {
  it('parses path and query from the hash', () => {
    const route = parseHash('#/assets?status=inbox&q=%E6%9D%83%E5%8A%9B')
    expect(route.path).toBe('/assets')
    expect(route.params.get('status')).toBe('inbox')
    expect(route.params.get('q')).toBe('权力')
  })

  it('falls back to the asset page for unknown or empty paths', () => {
    expect(parseHash('').path).toBe('/assets')
    expect(parseHash('#/nope?x=1').path).toBe('/assets')
  })

  it('builds a hash without a trailing question mark when empty', () => {
    expect(buildHash('/jobs', new URLSearchParams())).toBe('#/jobs')
    expect(buildHash('/jobs', new URLSearchParams({ status: 'failed' }))).toBe('#/jobs?status=failed')
  })

  it('navigate merges changes into the current query and drops empty values', () => {
    window.location.hash = '#/assets?q=权力&status=inbox'
    navigate('/assets', { status: 'read', tag: null, page: '' })
    expect(window.location.hash).toBe('#/assets?q=%E6%9D%83%E5%8A%9B&status=read')
    navigate('/jobs', { x: '1' })
    expect(window.location.hash).toBe('#/jobs?x=1')
  })
})
