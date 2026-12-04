import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MarkdownView } from './MarkdownView'

describe('MarkdownView', () => {
  it('renders headings and lists', () => {
    render(<MarkdownView markdown={'# 标题\n\n- 要点一\n- 要点二'} />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('标题')
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })

  it('strips scripts and event handlers from untrusted content', () => {
    const { container } = render(
      <MarkdownView markdown={'<script>alert(1)</script><img src="x" onerror="alert(2)"><b>bold</b>'} />,
    )
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')?.hasAttribute('onerror')).toBe(false)
    expect(container.querySelector('b')).toHaveTextContent('bold')
  })

  it('shows a placeholder for empty content', () => {
    render(<MarkdownView markdown="  " />)
    expect(screen.getByText('（暂无内容）')).toBeInTheDocument()
  })
})
