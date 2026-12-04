import { useMemo } from 'react'
import DOMPurify from 'dompurify'
import { marked, type Tokens } from 'marked'

marked.setOptions({ gfm: true, breaks: false })

// 蒸馏正文里的 # 一级标题不能和页面的 h1 抢层级：整体降三级，h1→h4、h2→h5、h3→h6
const renderer = new marked.Renderer()
renderer.heading = function ({ depth, text }: Tokens.Heading) {
  const level = Math.min(6, depth + 3)
  return `<h${level}>${text}</h${level}>\n`
}
marked.use({ renderer })

interface Props {
  markdown: string
  className?: string
}

/** 渲染 Markdown；内容来自抖音转写与 agent 输出，一律先过 DOMPurify（禁图片，防外链探测）。 */
export function MarkdownView({ markdown, className }: Props) {
  const html = useMemo(() => {
    const raw = marked.parse(markdown ?? '', { async: false }) as string
    return DOMPurify.sanitize(raw, {
      FORBID_TAGS: ['style', 'form', 'input', 'button', 'iframe', 'img', 'video', 'audio'],
      FORBID_ATTR: ['onerror', 'onclick', 'onload', 'style'],
    })
  }, [markdown])
  if (!markdown.trim()) return <p className="muted">（暂无内容）</p>
  return <div className={`markdown ${className ?? ''}`} dangerouslySetInnerHTML={{ __html: html }} />
}
