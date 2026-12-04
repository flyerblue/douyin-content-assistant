import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AssetList } from './AssetList'
import { makeItem } from '../test/fixtures'

const base = {
  total: 2,
  selectedId: 2,
  loading: false,
  error: null,
  filtered: false,
  onSelect: vi.fn(),
  onRetry: () => {},
  onClearFilters: () => {},
  onLoadMore: null,
}

describe('AssetList', () => {
  it('renders items with title, meta, level and status badges, and marks the selected one', () => {
    const onSelect = vi.fn()
    render(
      <AssetList
        {...base}
        onSelect={onSelect}
        items={[makeItem(), makeItem({ id: 2, title: '', video_id: '9', tags: [], level: 'distill', distill_status: 'running' })]}
      />,
    )
    expect(screen.getByText('共 2 条')).toBeInTheDocument()
    expect(screen.getByText('世界想象史：赛博朋克')).toBeInTheDocument()
    expect(screen.getByText('未命名作品 9')).toBeInTheDocument()
    expect(screen.getAllByText('解析')).toHaveLength(1)
    expect(screen.getByText('蒸馏')).toBeInTheDocument()
    expect(screen.getByText('蒸馏中')).toBeInTheDocument()
    expect(screen.getAllByText('收件箱')).toHaveLength(2)
    expect(screen.getByText('#科技')).toBeInTheDocument()
    const buttons = screen.getAllByRole('button')
    expect(buttons[1]).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(buttons[0])
    expect(onSelect).toHaveBeenCalledWith(1)
  })

  it('distinguishes an empty library from a filtered-empty result and offers to clear filters', () => {
    const { rerender } = render(<AssetList {...base} items={[]} total={0} selectedId={null} />)
    expect(screen.getByText('还没有资产')).toBeInTheDocument()
    const onClearFilters = vi.fn()
    rerender(<AssetList {...base} items={[]} total={0} selectedId={null} filtered onClearFilters={onClearFilters} />)
    expect(screen.getByText('没有符合筛选条件的资产')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '清空筛选' }))
    expect(onClearFilters).toHaveBeenCalled()
  })

  it('shows loading and error states and a load-more button', () => {
    const { rerender } = render(<AssetList {...base} items={[]} total={0} selectedId={null} loading />)
    expect(screen.getByRole('status')).toHaveTextContent('正在加载资产')
    const onRetry = vi.fn()
    rerender(<AssetList {...base} items={[]} total={0} selectedId={null} error="服务未启动" onRetry={onRetry} />)
    expect(screen.getByRole('alert')).toHaveTextContent('服务未启动')
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(onRetry).toHaveBeenCalled()
    const onLoadMore = vi.fn()
    rerender(<AssetList {...base} items={[makeItem()]} total={5} selectedId={null} onLoadMore={onLoadMore} />)
    expect(screen.getByText(/已显示 1 条/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '加载更多' }))
    expect(onLoadMore).toHaveBeenCalled()
  })
})
