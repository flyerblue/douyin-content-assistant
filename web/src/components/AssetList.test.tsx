import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { makeItem } from '../test/fixtures'
import { AssetList } from './AssetList'

describe('AssetList', () => {
  it('renders items with title, meta and badges, and marks the selected one', () => {
    const onSelect = vi.fn()
    render(
      <AssetList
        items={[makeItem(), makeItem({ id: 2, title: '', video_id: '9', tags: [] })]}
        total={2}
        selectedId={2}
        loading={false}
        error={null}
        onSelect={onSelect}
        onRetry={() => {}}
      />,
    )
    expect(screen.getByText('共 2 条')).toBeInTheDocument()
    expect(screen.getByText('世界想象史：赛博朋克')).toBeInTheDocument()
    expect(screen.getByText('未命名作品 9')).toBeInTheDocument()
    expect(screen.getAllByText('收件箱')).toHaveLength(2)
    expect(screen.getAllByText('内容')).toHaveLength(2)
    expect(screen.getAllByText('收藏')).toHaveLength(2)
    expect(screen.getByText('#科技')).toBeInTheDocument()
    const buttons = screen.getAllByRole('button')
    expect(buttons[1]).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(buttons[0])
    expect(onSelect).toHaveBeenCalledWith(1)
  })

  it('shows the empty state with a hint when there are no items', () => {
    render(<AssetList items={[]} total={0} selectedId={null} loading={false} error={null} onSelect={() => {}} onRetry={() => {}} />)
    expect(screen.getByText('还没有匹配的资产')).toBeInTheDocument()
    expect(screen.getByText(/立即检查/)).toBeInTheDocument()
  })

  it('shows loading and error states', () => {
    const { rerender } = render(<AssetList items={[]} total={0} selectedId={null} loading error={null} onSelect={() => {}} onRetry={() => {}} />)
    expect(screen.getByRole('status')).toHaveTextContent('正在加载资产')
    const onRetry = vi.fn()
    rerender(<AssetList items={[]} total={0} selectedId={null} loading={false} error="服务未启动" onSelect={() => {}} onRetry={onRetry} />)
    expect(screen.getByRole('alert')).toHaveTextContent('服务未启动')
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(onRetry).toHaveBeenCalled()
  })
})
