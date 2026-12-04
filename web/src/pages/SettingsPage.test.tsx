import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SettingsResponse } from '../api/types'
import { SettingsPage } from './SettingsPage'
import { api } from '../api/client'

vi.mock('../api/client', () => ({
  api: {
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
    status: vi.fn(),
    testNotify: vi.fn(),
  },
  ApiError: class extends Error {},
}))

const response: SettingsResponse = {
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
      distill: { skill: 'none', agent: 'claude', params: {}, min_spoken_chars: 300 },
      notify: { provider: 'none', webhook: '', on_new_asset: true, on_job_failed: false },
    },
    skills: { cangjie_path: '', nuwa_path: '' },
    agents: { commands: { claude: ['claude', '-p'] }, timeout_seconds: 900, max_prompt_chars: 60000 },
    host: '127.0.0.1',
    port: 18790,
  },
  cli_path_resolved: 'cli',
  cli_available: true,
  skills: { cangjie: true, nuwa: true },
  agents: ['claude'],
  agents_installed: { claude: true },
}

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.getSettings).mockResolvedValue(response)
    vi.mocked(api.status).mockResolvedValue({ data_dir: 'D:/data' } as never)
  })

  it('renders the prefix → level editor, blocks duplicate prefixes before saving', async () => {
    render(<SettingsPage />)
    expect(await screen.findAllByLabelText(/个前缀$/)).toHaveLength(3)
    expect(screen.getByRole('button', { name: '保存设置' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('第 2 个前缀'), { target: { value: 'bc' } })
    fireEvent.click(screen.getByRole('button', { name: '保存设置' }))
    expect(await screen.findByText('同一个前缀不能对应两个层级')).toBeInTheDocument()
    expect(api.updateSettings).not.toHaveBeenCalled()
  })

  it('validates numeric ranges in Chinese instead of leaking pydantic text', async () => {
    render(<SettingsPage />)
    await screen.findByLabelText('每次检查条数（1–30）')
    fireEvent.change(screen.getByLabelText('每次检查条数（1–30）'), { target: { value: '50' } })
    fireEvent.click(screen.getByRole('button', { name: '保存设置' }))
    expect(await screen.findByText('每次检查条数要在 1 到 30 之间')).toBeInTheDocument()
    expect(api.updateSettings).not.toHaveBeenCalled()
  })

  it('saves levels and like_level, and the test-notify button waits for a clean form', async () => {
    const updated: SettingsResponse = JSON.parse(JSON.stringify(response))
    updated.settings.triggers.like_level = 'distill'
    updated.settings.pipeline.notify = { ...updated.settings.pipeline.notify, provider: 'wecom', webhook: 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k' }
    vi.mocked(api.updateSettings).mockResolvedValue(updated)
    render(<SettingsPage />)
    await screen.findByLabelText('点赞默认层级')
    fireEvent.change(screen.getByLabelText('点赞默认层级'), { target: { value: 'distill' } })
    fireEvent.change(screen.getByLabelText('通道'), { target: { value: 'wecom' } })
    expect(screen.getByRole('button', { name: '发送测试通知' })).toBeDisabled() // 未保存
    fireEvent.change(screen.getByLabelText('webhook'), { target: { value: 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k' } })
    fireEvent.click(screen.getByRole('button', { name: '保存设置' }))
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalled())
    const sent = vi.mocked(api.updateSettings).mock.calls[0][0] as { triggers: { like_level: string }; pipeline: { notify: { webhook: string } } }
    expect(sent.triggers.like_level).toBe('distill')
    expect(sent.pipeline.notify.webhook).toContain('key=k')
    expect(await screen.findByRole('status')).toHaveTextContent('设置已保存')
    expect(screen.getByRole('button', { name: '保存设置' })).toBeDisabled() // 保存后不再提示"未保存"
    expect(screen.getByRole('button', { name: '发送测试通知' })).toBeEnabled()
  })

  it('shows where the data lives', async () => {
    render(<SettingsPage />)
    expect(await screen.findByText('D:/data')).toBeInTheDocument()
  })
})
