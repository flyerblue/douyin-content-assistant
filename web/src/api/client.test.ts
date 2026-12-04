import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, resetSessionToken } from './client'

afterEach(() => {
  vi.unstubAllGlobals()
  resetSessionToken()
})

describe('api client', () => {
  it('encodes filters and skips empty values', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)
    await api.listAssets({ q: '权力 关系', status: 'inbox', kind: '', page: 1 })
    const url = String(fetchMock.mock.calls[0][0])
    expect(url.startsWith('/api/assets?')).toBe(true)
    const params = new URLSearchParams(url.split('?')[1])
    expect(params.get('q')).toBe('权力 关系')
    expect(params.get('status')).toBe('inbox')
    expect(params.has('kind')).toBe(false)
  })

  it('attaches the session token to write requests', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ token: 't0ken' }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await api.retryJob(3)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/session')
    const [url, init] = fetchMock.mock.calls[1]
    expect(url).toBe('/api/jobs/3/retry')
    expect((init as RequestInit).headers).toMatchObject({ 'X-DCA-Token': 't0ken' })
  })

  it('surfaces the server detail text on 4xx', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(() =>
        Promise.resolve(new Response(JSON.stringify({ detail: 'status 只能是 inbox' }), { status: 400 })),
      ),
    )
    await expect(api.patchAsset(1, { status: 'bogus' })).rejects.toMatchObject({
      status: 400,
      message: 'status 只能是 inbox',
    })
  })

  it('maps network failures to ApiError(0)', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(api.status()).rejects.toBeInstanceOf(ApiError)
  })

  it('returns raw text for markdown', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('# 标题', { status: 200 })))
    expect(await api.assetMarkdown(3)).toBe('# 标题')
  })
})
