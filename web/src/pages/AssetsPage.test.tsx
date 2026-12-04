import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AssetsPage } from './AssetsPage'
import { api } from '../api/client'
import { makeDetail, makeItem } from '../test/fixtures'
import type { SettingsResponse } from '../api/types'

vi.mock('../api/client', () => ({
  api: {
    listAssets: vi.fn(),
    listTags: vi.fn(),
    getAsset: vi.fn(),
    getSettings: vi.fn(),
    cliCheck: vi.fn(),
    pollNow: vi.fn(),
    patchAsset: vi.fn(),
    deleteAsset: vi.fn(),
    assetMarkdown: vi.fn(),
    startDistill: vi.fn(),
    exportUrl: (format: string) => `/api/assets/export?format=${format}`,
  },
  notifyAssetsChanged: vi.fn(),
}))

const settings = { agents: ['claude'], agents_installed: { claude: true }, settings: { pipeline: { distill: { agent: 'claude' } } } } as unknown as SettingsResponse

describe('AssetsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.location.hash = '#/assets'
    vi.mocked(api.listAssets).mockResolvedValue({ items: [makeItem()], total: 1, page: 1, page_size: 50 })
    vi.mocked(api.listTags).mockResolvedValue([{ name: '科技', count: 1 }])
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail({ transcript: '正文' }))
    vi.mocked(api.getSettings).mockResolvedValue(settings)
    vi.mocked(api.cliCheck).mockResolvedValue({ available: true, path: 'x', logged_in: true, credential_status: 'valid', expires_at: '', error: '' })
  })

  it('defaults to the inbox view and sends filters from the URL to the API', async () => {
    render(<AssetsPage params={new URLSearchParams('')} />)
    expect(await screen.findByText('世界想象史：赛博朋克')).toBeInTheDocument()
    expect(api.listAssets).toHaveBeenCalledWith(expect.objectContaining({ status: 'inbox' }))
    expect(screen.getByLabelText('状态')).toHaveValue('inbox')
  })

  it('writes filter changes back to the URL and keeps other filters', async () => {
    window.location.hash = '#/assets?status=all'
    render(<AssetsPage params={new URLSearchParams('status=all')} />)
    expect(await screen.findByText('世界想象史：赛博朋克')).toBeInTheDocument()
    expect(api.listAssets).toHaveBeenCalledWith(expect.objectContaining({ status: '' }))
    fireEvent.change(screen.getByLabelText('层级'), { target: { value: 'distill' } })
    await waitFor(() => expect(window.location.hash).toContain('level=distill'))
    expect(window.location.hash).toContain('status=all')
  })

  it('opens the selected asset and shows the sync button, export links and tag options', async () => {
    window.location.hash = '#/assets?selected=1'
    render(<AssetsPage params={new URLSearchParams('selected=1')} />)
    expect(await screen.findByText('正文')).toBeInTheDocument()
    expect(api.getAsset).toHaveBeenCalledWith(1)
    expect(screen.getByRole('button', { name: '立即同步' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '导出 JSON' })).toHaveAttribute('href', '/api/assets/export?format=json')
    expect(screen.getByRole('option', { name: '科技（1）' })).toBeInTheDocument()
  })

  it('surfaces sync results and CLI problems', async () => {
    vi.mocked(api.pollNow).mockResolvedValue({ id: 1, started_at: 1, finished_at: 2, status: 'ok', found: 3, created: 1, message: '扫描到 3 条，新入库 1 条' })
    vi.mocked(api.cliCheck).mockResolvedValue({ available: true, path: 'x', logged_in: false, credential_status: 'expired', expires_at: '', error: '登录态失效，请在终端执行 douyin-open-cli auth login' })
    render(<AssetsPage params={new URLSearchParams('')} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('抖音 CLI 登录态需要处理')
    fireEvent.click(screen.getByRole('button', { name: '立即同步' }))
    expect(await screen.findByRole('status')).toHaveTextContent('扫描到 3 条，新入库 1 条')
  })
})
