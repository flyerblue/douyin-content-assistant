import { useCallback, useEffect, useState } from 'react'
import type { SystemStatus } from './api/types'
import { api } from './api/client'
import { buildHash, navigate, useRoute, type RoutePath } from './lib/router'
import { AssetsPage } from './pages/AssetsPage'
import { SyncPage } from './pages/SyncPage'
import { SettingsPage } from './pages/SettingsPage'

const NAV: { path: RoutePath; label: string }[] = [
  { path: '/assets', label: '资产库' },
  { path: '/sync', label: '同步与任务' },
  { path: '/settings', label: '设置' },
]

export function App() {
  const route = useRoute()
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [reachable, setReachable] = useState(true)

  const loadStatus = useCallback(() => {
    api
      .status()
      .then((s) => {
        setStatus(s)
        setReachable(true)
      })
      .catch(() => setReachable(false))
  }, [])

  useEffect(() => {
    loadStatus()
    const timer = window.setInterval(loadStatus, 15000)
    const onChanged = () => loadStatus()
    window.addEventListener('dca:assets-changed', onChanged)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('dca:assets-changed', onChanged)
    }
  }, [loadStatus])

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
                {item.path === '/assets' && status && status.counts.inbox > 0 && (
                  <span className="nav__count" aria-label={`${status.counts.inbox} 条待处理`}>
                    {status.counts.inbox}
                  </span>
                )}
              </a>
            </li>
          ))}
        </ul>
        <div className="sidebar__foot muted">
          {status ? (
            <>
              <div>
                <span className={`dot ${status.scheduler.alive ? 'dot--ok' : 'dot--err'}`} aria-hidden="true" />
                自动检查{status.scheduler.alive ? '运行中' : '未启动'}
              </div>
              <div>{status.counts.total} 条资产</div>
              {!status.cli.available && <div className="err">未找到抖音 CLI</div>}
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
        {route.path === '/sync' && <SyncPage onSelectAsset={openAsset} initialJob={route.params.get('job')} />}
        {route.path === '/settings' && <SettingsPage />}
      </main>
    </div>
  )
}
