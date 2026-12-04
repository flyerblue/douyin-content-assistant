import type { ReactNode } from 'react'

export function Spinner({ label = '加载中' }: { label?: string }) {
  return (
    <div className="state state--loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  )
}

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="state state--empty">
      <p className="state__title">{title}</p>
      {hint && <p className="state__hint">{hint}</p>}
      {action}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state state--error" role="alert">
      <p className="state__title">出错了</p>
      <p className="state__hint">{message}</p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          重试
        </button>
      )}
    </div>
  )
}

export type NoticeTone = 'ok' | 'err' | 'info'

/** 固定在视口底部右侧的反馈条：不管用户滚到哪都能看到操作结果。 */
export function Toast({ message, tone = 'info' }: { message: string; tone?: NoticeTone }) {
  if (!message) return null
  return (
    <div className={`toast toast--${tone}`} role={tone === 'err' ? 'alert' : 'status'} aria-live={tone === 'err' ? 'assertive' : 'polite'}>
      {message}
    </div>
  )
}
