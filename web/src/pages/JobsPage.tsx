import { useEffect, useState } from 'react'
import type { Job } from '../api/types'
import { api } from '../api/client'
import { JobStatusBadge } from '../components/Badge'
import { EmptyState, ErrorState, Spinner } from '../components/States'
import { displayTitle, formatDateTime, formatDuration } from '../lib/format'

export function JobsPage({ onSelectAsset }: { onSelectAsset: (assetId: number) => void }) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState<number | null>(null)
  const [titles, setTitles] = useState<Record<number, string>>({})
  const [notice, setNotice] = useState('')

  const load = () => {
    api
      .listJobs()
      .then((res) => {
        setJobs(res.items)
        setError(null)
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  // 有排队 / 运行中的任务时每 3 秒刷新，否则只在用户操作后刷新
  const hasActive = jobs.some((j) => j.status === 'queued' || j.status === 'running')
  useEffect(() => {
    if (!hasActive) return
    const timer = window.setInterval(load, 3000)
    return () => window.clearInterval(timer)
  }, [hasActive])

  // 任务只带 asset_id，标题单独补齐一次
  useEffect(() => {
    const missing = jobs.map((j) => j.asset_id).filter((id): id is number => id !== null && !(id in titles))
    if (missing.length === 0) return
    Promise.all(
      missing.map((id) =>
        api.getAsset(id).then((a) => [id, displayTitle(a.title, a.video_id)] as const).catch(() => null),
      ),
    ).then((pairs) => {
      const found = Object.fromEntries(pairs.filter((p): p is readonly [number, string] => p !== null))
      if (Object.keys(found).length) setTitles((prev) => ({ ...prev, ...found }))
    })
  }, [jobs, titles])

  const retry = async (id: number) => {
    try {
      await api.retryJob(id)
      setNotice(`任务 #${id} 已重新排队`)
      load()
    } catch (err) {
      setNotice(`重试失败：${(err as Error).message}`)
    }
    window.setTimeout(() => setNotice(''), 3000)
  }

  if (loading && jobs.length === 0) return <Spinner label="正在加载任务" />
  if (error) return <ErrorState message={error} onRetry={load} />

  return (
    <div className="page">
      <header className="page__header">
        <h1>任务</h1>
        <p className="muted">管线任务：取转写 → 分类 → 结构化 → 蒸馏；蒸馏任务由详情页发起。</p>
      </header>
      <p className="detail__notice" role="status" aria-live="polite">
        {notice}
      </p>
      {jobs.length === 0 ? (
        <EmptyState title="还没有任务" hint="「触发」页点「立即检查」后，新收藏会在这里出现处理进度。" />
      ) : (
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
              <>
                <tr key={job.id} className={job.status === 'failed' ? 'row--failed' : undefined}>
                  <td>{job.id}</td>
                  <td>{job.kind === 'pipeline' ? '管线' : '蒸馏'}</td>
                  <td>
                    {job.asset_id !== null ? (
                      <button type="button" className="link" onClick={() => onSelectAsset(job.asset_id!)}>
                        {titles[job.asset_id] ?? `资产 #${job.asset_id}`}
                      </button>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>
                    <JobStatusBadge status={job.status} />
                  </td>
                  <td className={job.status === 'failed' ? 'cell--error' : undefined}>{job.status === 'failed' ? job.error || '失败' : job.stage || '—'}</td>
                  <td className="muted">{formatDateTime(job.created_at)}</td>
                  <td className="muted">{formatDuration(job.started_at, job.finished_at)}</td>
                  <td>
                    <button
                      type="button"
                      className="link"
                      aria-expanded={expanded === job.id}
                      onClick={() => setExpanded((cur) => (cur === job.id ? null : job.id))}
                    >
                      {expanded === job.id ? '收起' : '日志'}
                    </button>
                    {job.status === 'failed' && (
                      <button type="button" className="link" onClick={() => void retry(job.id)}>
                        重试
                      </button>
                    )}
                  </td>
                </tr>
                {expanded === job.id && (
                  <tr key={`${job.id}-log`} className="row--log">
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
              </>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
