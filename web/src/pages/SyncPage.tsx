import { Fragment, useCallback, useEffect, useState } from 'react'
import type { Job, JobStatus, Run, TriggerEvent } from '../api/types'
import { api } from '../api/client'
import { JobStatusBadge, LevelBadge } from '../components/Badge'
import { EmptyState, ErrorState, Spinner, Toast, type NoticeTone } from '../components/States'
import { RUN_STATUS_LABELS, describeError, formatDateTime, formatDuration, stageLabel } from '../lib/format'

const RUN_TONES: Record<string, 'ok' | 'warn' | 'err' | 'neutral'> = { ok: 'ok', partial: 'warn', failed: 'err' }
const JOB_STATUS_OPTIONS = [
  { value: '', label: '全部任务' },
  { value: 'running', label: '运行中' },
  { value: 'queued', label: '排队中' },
  { value: 'failed', label: '失败' },
  { value: 'done', label: '完成' },
]

/** 同步与任务：调度状态 + 立即检查 → 任务队列 → 轮询记录 → 触发事件，一页看完。 */
export function SyncPage({ onSelectAsset, initialJob }: { onSelectAsset: (id: number) => void; initialJob?: string | null }) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [jobFilter, setJobFilter] = useState<JobStatus | ''>('')
  const [runs, setRuns] = useState<Run[]>([])
  const [events, setEvents] = useState<TriggerEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<number | null>(initialJob ? Number(initialJob) : null)
  const [polling, setPolling] = useState(false)
  const [notice, setNotice] = useState<{ tone: NoticeTone; text: string } | null>(null)
  const [nextPollAt, setNextPollAt] = useState<number | null>(null)
  const [intervalMinutes, setIntervalMinutes] = useState(5)

  const load = useCallback(() => {
    Promise.all([api.listJobs(jobFilter || undefined), api.listRuns(), api.listEvents(), api.status()])
      .then(([j, r, e, s]) => {
        setJobs(j.items)
        setRuns(r)
        setEvents(e)
        setNextPollAt(s.scheduler.next_poll_at)
        setIntervalMinutes(s.scheduler.interval_minutes)
        setError(null)
      })
      .catch((err: Error) => setError(describeError(err.message)))
      .finally(() => setLoading(false))
  }, [jobFilter])

  useEffect(() => {
    load()
  }, [load])

  // 有排队 / 运行中的任务时每 3 秒刷新
  const hasActive = jobs.some((j) => j.status === 'queued' || j.status === 'running')
  useEffect(() => {
    if (!hasActive) return
    const timer = window.setInterval(load, 3000)
    return () => window.clearInterval(timer)
  }, [hasActive, load])

  const flash = (tone: NoticeTone, text: string) => {
    setNotice({ tone, text })
    window.setTimeout(() => setNotice(null), 5000)
  }

  const pollNow = async () => {
    setPolling(true)
    try {
      const run = await api.pollNow()
      flash(run.status === 'failed' ? 'err' : 'ok', run.message)
      load()
    } catch (err) {
      flash('err', describeError((err as Error).message))
    } finally {
      setPolling(false)
    }
  }

  const retry = async (id: number) => {
    try {
      await api.retryJob(id)
      flash('ok', `任务 #${id} 已重新排队`)
      load()
    } catch (err) {
      flash('err', describeError((err as Error).message))
    }
  }

  if (loading && jobs.length === 0 && runs.length === 0) return <Spinner label="正在加载" />
  if (error) return <ErrorState message={error} onRetry={load} />

  return (
    <div className="page">
      <header className="page__header">
        <h1>同步与任务</h1>
        <button type="button" className="btn btn--primary" onClick={() => void pollNow()} disabled={polling}>
          {polling ? '正在同步…' : '立即同步'}
        </button>
      </header>
      <p className="muted">
        每 {intervalMinutes} 分钟自动检查一次新收藏与评论
        {nextPollAt ? ` · 下次 ${formatDateTime(nextPollAt)}` : ''}
      </p>

      <section className="panel">
        <div className="panel__head">
          <h2>任务</h2>
          <label className="inline-field">
            筛选
            <select value={jobFilter} onChange={(e) => setJobFilter(e.target.value as JobStatus | '')}>
              {JOB_STATUS_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        {jobs.length === 0 ? (
          <EmptyState title="还没有任务" hint="在抖音收藏视频，或评论「jx 帮我总结」这类句子后点「立即同步」。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">#</th>
                  <th scope="col">类型</th>
                  <th scope="col">资产</th>
                  <th scope="col">状态</th>
                  <th scope="col">阶段</th>
                  <th scope="col">创建</th>
                  <th scope="col">耗时</th>
                  <th scope="col">
                    <span className="visually-hidden">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <Fragment key={job.id}>
                    <tr className={job.status === 'failed' ? 'row--failed' : undefined}>
                      <td>{job.id}</td>
                      <td className="nowrap">{job.kind === 'pipeline' ? '处理' : '蒸馏'}</td>
                      <td>
                        {job.asset_id !== null ? (
                          <button type="button" className="link" onClick={() => onSelectAsset(job.asset_id!)}>
                            {job.asset_title?.trim() || `资产 #${job.asset_id}`}
                          </button>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td>
                        <JobStatusBadge status={job.status} />
                      </td>
                      <td className={job.status === 'failed' ? 'cell--error' : undefined}>
                        {job.status === 'failed' ? describeError(job.error || '失败') : stageLabel(job.stage) || '—'}
                      </td>
                      <td className="muted nowrap">{formatDateTime(job.created_at)}</td>
                      <td className="muted nowrap">{formatDuration(job.started_at, job.finished_at)}</td>
                      <td className="nowrap">
                        <button
                          type="button"
                          className="link"
                          aria-expanded={expanded === job.id}
                          onClick={() => setExpanded((cur) => (cur === job.id ? null : job.id))}
                        >
                          {expanded === job.id ? '收起' : '日志'}
                        </button>
                        {job.status === 'failed' && (
                          <>
                            {' · '}
                            <button type="button" className="link" onClick={() => void retry(job.id)}>
                              重试
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                    {expanded === job.id && (
                      <tr className="row--log">
                        <td colSpan={8}>
                          <ol className="log">
                            {job.log.length === 0 && <li className="muted">暂无日志</li>}
                            {job.log.map((entry, i) => (
                              <li key={i}>
                                <span className="log__time muted">{formatDateTime(entry.ts)}</span> {entry.message}
                              </li>
                            ))}
                          </ol>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>同步记录</h2>
        {runs.length === 0 ? (
          <EmptyState title="还没有同步记录" hint="点「立即同步」或等下一次定时检查。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">时间</th>
                  <th scope="col">结果</th>
                  <th scope="col">扫描</th>
                  <th scope="col">新入库</th>
                  <th scope="col">说明</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => (
                  <tr key={run.id}>
                    <td className="muted nowrap">{formatDateTime(run.started_at)}</td>
                    <td>
                      <span className={`badge badge--${RUN_TONES[run.status] ?? 'neutral'}`}>{RUN_STATUS_LABELS[run.status] ?? run.status}</span>
                    </td>
                    <td>{run.found}</td>
                    <td>{run.created}</td>
                    <td className={run.status === 'failed' ? 'cell--error' : 'muted'}>{run.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>触发事件</h2>
        {events.length === 0 ? (
          <EmptyState title="还没有触发事件" hint="在抖音收藏视频，或评论 bc / jx / zl 开头的句子，再点「立即同步」。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">时间</th>
                  <th scope="col">来源</th>
                  <th scope="col">层级</th>
                  <th scope="col">评论 / 提示词</th>
                  <th scope="col">任务</th>
                  <th scope="col">资产</th>
                </tr>
              </thead>
              <tbody>
                {events.map((event) => (
                  <tr key={event.id}>
                    <td className="muted nowrap">{formatDateTime(event.occurred_at)}</td>
                    <td className="nowrap">{event.source === 'favorite' ? '收藏' : event.source === 'like' ? '点赞' : '评论'}</td>
                    <td>
                      <LevelBadge level={event.level} />
                    </td>
                    <td className="cell--wrap">{event.comment_text || '—'}</td>
                    <td className="nowrap">{event.job_id ? `#${event.job_id}` : <span className="muted">待处理</span>}</td>
                    <td>
                      {event.asset_id !== null ? (
                        <button type="button" className="link" onClick={() => onSelectAsset(event.asset_id!)}>
                          查看
                        </button>
                      ) : (
                        <span className="muted">{event.video_id}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <Toast message={notice?.text ?? ''} tone={notice?.tone ?? 'info'} />
    </div>
  )
}

