import { useEffect, useState } from 'react'
import type { SystemStatus } from './api/types'
import { api } from './api/client'
import { buildHash, navigate, useRoute, type RoutePath } from './lib/router'
import { AssetsPage } from './pages/AssetsPage'
import { JobsPage } from './pages/JobsPage'
import { TriggersPage } from './pages/TriggersPage'
import { SettingsPage } from './pages/SettingsPage'

const NAV: { path: RoutePath; label: string }[] = [
  { path: '/assets', label: '资产库' },
  { path: '/jobs', label: '任务' },
  { path: '/triggers', label: '触发' },
  { path: '/settings', label: '设置' },
]

export function App() {
  const route = useRoute()
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [reachable, setReachable] = useState(true)

  useEffect(() => {
    let cancelled = false
    const load = () =>
      api
        .status()
        .then((s) => !cancelled && (setStatus(s), setReachable(true)))
        .catch(() => !cancelled && setReachable(false))
    load()
    const timer = window.setInterval(load, 15000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [])

  const openAsset = (assetId: number) => navigate('/assets', { selected: String(assetId) })

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="主导航">
        <a className="brand" href={buildHash('/assets', new URLSearchParams())}>
          抖音内容助手
        </a>
        <ul className="nav">
          {NAV.map((item) => (
            <li key={item.path}>
              <a
                href={buildHash(item.path, new URLSearchParams())}
                className={`nav__link ${route.path === item.path ? 'nav__link--active' : ''}`}
                aria-current={route.path === item.path ? 'page' : undefined}
              >
                {item.label}
                {item.path === '/assets' && status && <span className="nav__count">{status.counts.inbox}</span>}
              </a>
            </li>
          ))}
        </ul>
        <div className="sidebar__foot muted">
          {status ? (
            <>
              <span className={`dot ${status.scheduler.alive ? 'dot--ok' : 'dot--err'}`} aria-hidden="true" />
              调度{status.scheduler.alive ? '运行中' : '未启动'} · {status.counts.total} 条资产
              {!status.cli.available && <span className="err"> · CLI 未找到</span>}
            </>
          ) : reachable ? (
            '连接中…'
          ) : (
            <span className="err">本地服务未启动</span>
          )}
        </div>
      </nav>
      <main className="main">
        {route.path === '/assets' && <AssetsPage params={route.params} />}
        {route.path === '/jobs' && <JobsPage onSelectAsset={openAsset} />}
        {route.path === '/triggers' && <TriggersPage onSelectAsset={openAsset} />}
        {route.path === '/settings' && <SettingsPage />}
      </main>
    </div>
  )
}
