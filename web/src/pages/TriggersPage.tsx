import { useEffect, useState } from 'react'
import type { Run, SystemStatus, TriggerEvent } from '../api/types'
import { api } from '../api/client'
import { Badge } from '../components/Badge'
import { EmptyState, ErrorState, Spinner } from '../components/States'
import { SOURCE_LABELS, formatDateTime } from '../lib/format'

const RUN_TONES: Record<string, 'ok' | 'warn' | 'err'> = { ok: 'ok', partial: 'warn', failed: 'err' }

export function TriggersPage({ onSelectAsset }: { onSelectAsset: (assetId: number) => void }) {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [runs, setRuns] = useState<Run[]>([])
  const [events, setEvents] = useState<TriggerEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [polling, setPolling] = useState(false)
  const [notice, setNotice] = useState('')

  const load = () => {
    Promise.all([api.status(), api.listRuns(), api.listEvents()])
      .then(([s, r, e]) => {
        setStatus(s)
        setRuns(r)
        setEvents(e)
        setError(null)
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  const pollNow = async () => {
    setPolling(true)
    try {
      const run = await api.pollNow()
      setNotice(`检查完成：${run.message}`)
      load()
    } catch (err) {
      setNotice(`检查失败：${(err as Error).message}`)
    } finally {
      setPolling(false)
      window.setTimeout(() => setNotice(''), 5000)
    }
  }

  if (loading && !status) return <Spinner label="正在加载触发状态" />
  if (error) return <ErrorState message={error} onRetry={load} />

  const scheduler = status!.scheduler
  return (
    <div className="page">
      <header className="page__header">
        <h1>触发</h1>
        <button type="button" className="btn btn--primary" onClick={() => void pollNow()} disabled={polling || !scheduler.alive}>
          {polling ? '正在检查…' : '立即检查'}
        </button>
      </header>
      <p className="muted">
        调度{scheduler.alive ? '运行中' : '未启动'} · 每 {scheduler.interval_minutes} 分钟检查一次 · 下次{' '}
        {formatDateTime(scheduler.next_poll_at)}
        {scheduler.last_error && <span className="cell--error"> · 上次异常：{scheduler.last_error}</span>}
      </p>
      <p className="detail__notice" role="status" aria-live="polite">
        {notice}
      </p>

      <section className="panel">
        <h2>检查记录</h2>
        {runs.length === 0 ? (
          <EmptyState title="还没有检查记录" hint="点「立即检查」或等待下一次定时检查。" />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">时间</th>
                <th scope="col">结果</th>
                <th scope="col">候选</th>
                <th scope="col">新增</th>
                <th scope="col">说明</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id}>
                  <td className="muted">{formatDateTime(run.started_at)}</td>
                  <td>
                    <Badge tone={RUN_TONES[run.status] ?? 'neutral'}>{run.status}</Badge>
                  </td>
                  <td>{run.found}</td>
                  <td>{run.created}</td>
                  <td className={run.status === 'failed' ? 'cell--error' : 'muted'}>{run.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="panel">
        <h2>触发事件</h2>
        {events.length === 0 ? (
          <EmptyState title="还没有触发事件" hint="在抖音收藏视频，或评论「解析」「jx 提示词」后点「立即检查」。" />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">时间</th>
                <th scope="col">来源</th>
                <th scope="col">评论 / 提示词</th>
                <th scope="col">作品</th>
                <th scope="col">任务</th>
              </tr>
            </thead>
            <tbody>
              {events.map((event) => (
                <tr key={event.id}>
                  <td className="muted">{formatDateTime(event.occurred_at)}</td>
                  <td>{SOURCE_LABELS[event.source]}</td>
                  <td>
                    {event.comment_text || '—'}
                    {event.prompt && <span className="badge badge--accent">agent</span>}
                  </td>
                  <td>
                    {event.asset_id !== null ? (
                      <button type="button" className="link" onClick={() => onSelectAsset(event.asset_id!)}>
                        查看
                      </button>
                    ) : (
                      <span className="muted">{event.video_id}</span>
                    )}
                  </td>
                  <td className="muted">{event.job_id ? `#${event.job_id}` : '未处理'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}
