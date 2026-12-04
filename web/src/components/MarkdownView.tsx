import { useMemo } from 'react'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

marked.setOptions({ gfm: true, breaks: false })

interface Props {
  markdown: string
  className?: string
}

/** 渲染 Markdown；内容来自抖音转写与 agent 输出，一律先过 DOMPurify。 */
export function MarkdownView({ markdown, className }: Props) {
  const html = useMemo(() => {
    const raw = marked.parse(markdown ?? '', { async: false }) as string
    return DOMPurify.sanitize(raw, {
      FORBID_TAGS: ['style', 'form', 'input', 'button', 'iframe'],
      FORBID_ATTR: ['onerror', 'onclick', 'onload'],
    })
  }, [markdown])
  if (!markdown.trim()) return <p className="muted">（暂无内容）</p>
  return <div className={`markdown ${className ?? ''}`} dangerouslySetInnerHTML={{ __html: html }} />
}
