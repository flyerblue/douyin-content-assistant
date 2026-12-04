import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MarkdownView } from './MarkdownView'

describe('MarkdownView', () => {
  it('renders headings and lists', () => {
    render(<MarkdownView markdown={'# 标题\n\n## 小节\n\n- 要点一\n- 要点二'} />)
    // 页面自己有 h1-h3，正文里的标题整体降三级，避免层级倒跳
    expect(screen.getByRole('heading', { level: 4 })).toHaveTextContent('标题')
    expect(screen.getByRole('heading', { level: 5 })).toHaveTextContent('小节')
    expect(screen.queryByRole('heading', { level: 1 })).toBeNull()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })

  it('strips scripts and event handlers from untrusted content', () => {
    const { container } = render(
      <MarkdownView markdown={'<script>alert(1)</script><img src="x" onerror="alert(2)"><b>bold</b>'} />,
    )
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')).toBeNull() // 禁图片：防外链探测
    expect(container.querySelector('b')).toHaveTextContent('bold')
  })

  it('shows a placeholder for empty content', () => {
    render(<MarkdownView markdown="  " />)
    expect(screen.getByText('（暂无内容）')).toBeInTheDocument()
  })
})
