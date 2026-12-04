import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AssetsPage } from './AssetsPage'
import { api } from '../api/client'
import { makeDetail, makeItem } from '../test/fixtures'

vi.mock('../api/client', () => ({
  api: {
    listAssets: vi.fn(),
    listTags: vi.fn(),
    getAsset: vi.fn(),
    patchAsset: vi.fn(),
    deleteAsset: vi.fn(),
    assetMarkdown: vi.fn(),
    startDistill: vi.fn(),
    exportUrl: (format: string) => `/api/assets/export?format=${format}`,
  },
}))

describe('AssetsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.location.hash = '#/assets'
    vi.mocked(api.listAssets).mockResolvedValue({ items: [makeItem()], total: 1, page: 1, page_size: 100 })
    vi.mocked(api.listTags).mockResolvedValue([{ name: '科技', count: 1 }])
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail({ transcript: '正文' }))
  })

  it('loads the list with filters from the URL and writes filter changes back to the URL', async () => {
    window.location.hash = '#/assets?status=inbox'
    render(<AssetsPage params={new URLSearchParams('status=inbox')} />)
    expect(await screen.findByText('世界想象史：赛博朋克')).toBeInTheDocument()
    expect(api.listAssets).toHaveBeenCalledWith(expect.objectContaining({ status: 'inbox' }))
    fireEvent.change(screen.getByLabelText('类型'), { target: { value: 'content' } })
    await waitFor(() => expect(window.location.hash).toContain('kind=content'))
    expect(window.location.hash).toContain('status=inbox')
  })

  it('opens the selected asset in the detail pane', async () => {
    window.location.hash = '#/assets?selected=1'
    render(<AssetsPage params={new URLSearchParams('selected=1')} />)
    expect(await screen.findByText('正文')).toBeInTheDocument()
    expect(api.getAsset).toHaveBeenCalledWith(1)
  })

  it('shows export links and tag filter options', async () => {
    render(<AssetsPage params={new URLSearchParams()} />)
    await screen.findByText('世界想象史：赛博朋克')
    expect(screen.getByRole('link', { name: '导出 JSON' })).toHaveAttribute('href', '/api/assets/export?format=json')
    expect(screen.getByRole('option', { name: '科技（1）' })).toBeInTheDocument()
  })
})
