import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SettingsResponse } from '../api/types'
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
  notifyAssetsChanged: vi.fn(),
}))

const settings: SettingsResponse = {
  settings: {
    cli_path: '',
    poll_interval_minutes: 5,
    poll_on_startup: true,
    triggers: {
      favorite: true, like: false, comment: false,
      levels: [{ prefix: 'bc', level: 'save', label: '保存' }, { prefix: 'jx', level: 'parse', label: '解析' }, { prefix: 'zl', level: 'distill', label: '蒸馏' }],
      favorite_level: 'parse', like_level: 'parse', comment_lookback_hours: 72, poll_page_size: 20,
    },
    pipeline: {
      classify: { strategy: 'heuristic', min_spoken_chars: 120 },
      structure: { enabled: true },
      distill: { skill: 'none', agent: 'codex', params: {}, min_spoken_chars: 300 },
      notify: { provider: 'none', webhook: '', on_new_asset: true, on_job_failed: false },
    },
    skills: { cangjie_path: '', nuwa_path: '' },
    agents: { commands: { claude: ['claude', '-p'], codex: ['codex'] }, timeout_seconds: 900, max_prompt_chars: 60000 },
    host: '127.0.0.1',
    port: 18790,
  },
  cli_path_resolved: 'x',
  cli_available: true,
  skills: { cangjie: true, nuwa: false },
  agents: ['claude', 'codex'],
  agents_installed: { claude: true, codex: false },
}

const onChanged = vi.fn()
const onStatusChange = vi.fn()
const onDeleted = vi.fn()

function renderDetail(assetId: number | null = 1) {
  return render(<AssetDetail assetId={assetId} settings={settings} onChanged={onChanged} onStatusChange={onStatusChange} onDeleted={onDeleted} />)
}

describe('AssetDetail', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail())
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } })
  })

  it('shows the transcript, badges, file path and copy buttons', async () => {
    renderDetail()
    expect(await screen.findByText(/赛博朋克的核心/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('世界想象史')
    expect(screen.getByText('解析')).toBeInTheDocument()
    expect(screen.getByText(/赞 1.9 万/)).toBeInTheDocument()
    expect(screen.getByText(/\.md$/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '复制转写' }))
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringContaining('赛博朋克')))
    expect(await screen.findByRole('status')).toHaveTextContent('已复制转写')
  })

  it('uses the configured default agent and structured params instead of hand-written JSON', async () => {
    renderDetail()
    await screen.findByText(/赛博朋克的核心/)
    expect(screen.getByLabelText('交给哪个 AI 助手')).toHaveValue('codex')
    expect(screen.queryByLabelText(/参数（JSON/)).toBeNull()
    fireEvent.change(screen.getByLabelText('方式'), { target: { value: 'nuwa' } })
    fireEvent.click(screen.getByRole('button', { name: '开始蒸馏' }))
    expect(await screen.findByText('女娲需要知道提炼谁：填人物或主题名')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('请先修正蒸馏参数')
    expect(api.startDistill).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('人物或主题'), { target: { value: '芒格' } })
    vi.mocked(api.startDistill).mockResolvedValue({ id: 7 } as never)
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail({ distill_status: 'queued' }))
    fireEvent.click(screen.getByRole('button', { name: '开始蒸馏' }))
    await waitFor(() =>
      expect(api.startDistill).toHaveBeenCalledWith(1, { skill: 'nuwa', agent: 'codex', params: { subject: '芒格' } }),
    )
  })

  it('patches status through quick actions and tells the parent', async () => {
    vi.mocked(api.patchAsset).mockResolvedValue(makeDetail({ status: 'read' }))
    renderDetail()
    await screen.findByText(/赛博朋克的核心/)
    fireEvent.click(screen.getByRole('button', { name: '已读' }))
    await waitFor(() => expect(api.patchAsset).toHaveBeenCalledWith(1, { status: 'read' }))
    expect(onStatusChange).toHaveBeenCalledWith('read')
    expect(onChanged).toHaveBeenCalled()
  })

  it('autosaves notes on blur and reports server errors in Chinese', async () => {
    vi.mocked(api.patchAsset).mockRejectedValue(new Error('1 validation error for Settings poll_page_size Input should be less_than_or_equal_to 30'))
    renderDetail()
    await screen.findByText(/赛博朋克的核心/)
    const notes = screen.getByLabelText(/笔记/)
    fireEvent.change(notes, { target: { value: '我的笔记' } })
    fireEvent.blur(notes)
    await waitFor(() => expect(api.patchAsset).toHaveBeenCalledWith(1, { notes: '我的笔记' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/填得不合法/)
  })

  it('deletes after confirmation only and hands the id back', async () => {
    vi.mocked(api.deleteAsset).mockResolvedValue({ ok: true })
    renderDetail()
    await screen.findByText(/赛博朋克的核心/)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    expect(api.deleteAsset).not.toHaveBeenCalled()
    confirmSpy.mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    await waitFor(() => expect(api.deleteAsset).toHaveBeenCalledWith(1))
    expect(onDeleted).toHaveBeenCalledWith(1)
  })

  it('explains missing transcripts and offers to reclassify non-content videos', async () => {
    vi.mocked(api.getAsset).mockResolvedValue(makeDetail({ transcript: '一段口播', content_kind: 'visual' }))
    renderDetail()
    expect(await screen.findByRole('button', { name: '标为内容视频' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '标为内容视频' }))
    await waitFor(() => expect(api.patchAsset).toHaveBeenCalledWith(1, { content_kind: 'content' }))
  })
})
