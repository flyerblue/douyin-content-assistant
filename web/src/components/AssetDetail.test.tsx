import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { AssetDetail } from './AssetDetail'
import { makeDetail } from '../test/fixtures'

vi.mock('../api/client', () => ({
  api: {
    getAsset: vi.fn(),
    patchAsset: vi.fn(),
    deleteAsset: vi.fn(),
    assetMarkdown: vi.fn(),
    startDistill: vi.fn(),
  },
}))

const onChanged = vi.fn()

describe('AssetDetail', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail())
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } })
  })

  it('shows the transcript, meta and copy buttons', async () => {
    render(<AssetDetail assetId={1} onChanged={onChanged} />)
    expect(await screen.findByText(/赛博朋克的核心/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('世界想象史')
    expect(screen.getByText(/赞 1.9 万/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '复制转写' }))
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining('赛博朋克')))
    expect(await screen.findByRole('status')).toHaveTextContent('已复制转写')
  })

  it('patches status and notes through the api', async () => {
    vi.mocked(api.patchAsset).mockResolvedValue(makeDetail({ status: 'read', notes: '我的笔记' }))
    render(<AssetDetail assetId={1} onChanged={onChanged} />)
    await screen.findByText(/赛博朋克的核心/)
    fireEvent.change(screen.getByLabelText('状态'), { target: { value: 'read' } })
    await waitFor(() => expect(api.patchAsset).toHaveBeenCalledWith(1, { status: 'read' }))
    const notes = screen.getByLabelText('笔记')
    fireEvent.change(notes, { target: { value: '我的笔记' } })
    fireEvent.click(screen.getByRole('button', { name: '保存笔记' }))
    await waitFor(() => expect(api.patchAsset).toHaveBeenCalledWith(1, { notes: '我的笔记' }))
    expect(onChanged).toHaveBeenCalled()
  })

  it('refuses to distill with invalid JSON params and reports the error', async () => {
    render(<AssetDetail assetId={1} onChanged={onChanged} />)
    await screen.findByText(/赛博朋克的核心/)
    fireEvent.change(screen.getByLabelText(/参数（JSON/), { target: { value: '{bad' } })
    fireEvent.click(screen.getByRole('button', { name: '开始蒸馏' }))
    expect(await screen.findByRole('status')).toHaveTextContent('参数不是合法 JSON')
    expect(api.startDistill).not.toHaveBeenCalled()
  })

  it('deletes after confirmation only', async () => {
    vi.mocked(api.deleteAsset).mockResolvedValue({ ok: true })
    render(<AssetDetail assetId={1} onChanged={onChanged} />)
    await screen.findByText(/赛博朋克的核心/)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    expect(api.deleteAsset).not.toHaveBeenCalled()
    confirmSpy.mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    await waitFor(() => expect(api.deleteAsset).toHaveBeenCalledWith(1))
  })

  it('explains missing transcripts for visual videos', async () => {
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail({ transcript: '', content_kind: 'visual' }))
    render(<AssetDetail assetId={1} onChanged={onChanged} />)
    expect(await screen.findByText(/纯画面视频/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '复制转写' })).toBeDisabled()
  })
})
