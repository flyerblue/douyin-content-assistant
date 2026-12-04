import { useCallback, useEffect, useRef, useState } from 'react'
import type { AssetListItem, AssetStatus, CliCheck, SettingsResponse } from '../api/types'
import { api, notifyAssetsChanged } from '../api/client'
import { AssetList } from '../components/AssetList'
import { AssetDetail } from '../components/AssetDetail'
import { Toast, type NoticeTone } from '../components/States'
import { navigate } from '../lib/router'
import { describeError } from '../lib/format'
import { LEVEL_OPTIONS } from '../lib/format'

const KIND_OPTIONS = [
  { value: '', label: '全部类型' },
  { value: 'content', label: '内容' },
  { value: 'visual', label: '纯画面' },
  { value: 'unknown', label: '未分类' },
]
const STATUS_OPTIONS = [
  { value: 'inbox', label: '收件箱' },
  { value: 'all', label: '全部状态' },
  { value: 'read', label: '已读' },
  { value: 'archived', label: '归档' },
]
const SOURCE_OPTIONS = [
  { value: '', label: '全部来源' },
  { value: 'favorite', label: '收藏' },
  { value: 'like', label: '点赞' },
  { value: 'comment', label: '评论' },
]
const PAGE_SIZE = 50

export interface AssetsRouteState {
  params: URLSearchParams
}

/** 顶部前置检查条：只在 CLI 不可用或登录态失效时出现，并给出下一步。 */
function CliBanner({ onOpenSettings }: { onOpenSettings: () => void }) {
  const [check, setCheck] = useState<CliCheck | null>(null)
  const [hidden, setHidden] = useState(false)

  const run = useCallback(() => {
    api
      .cliCheck()
      .then(setCheck)
      .catch(() => setCheck(null))
  }, [])
  useEffect(run, [run])
  if (hidden || !check || !check.error) return null
  return (
    <div className="banner banner--warn" role="alert">
      <div>
        <strong>{check.available ? '抖音 CLI 登录态需要处理' : '还没找到抖音官方 CLI'}</strong>
        <p className="banner__hint">{check.error}</p>
      </div>
      <div className="banner__actions">
        <button type="button" className="btn" onClick={run}>
          重新检测
        </button>
        <button type="button" className="btn btn--link" onClick={onOpenSettings}>
          打开设置
        </button>
        <button type="button" className="btn btn--link" onClick={() => setHidden(true)} aria-label="暂时忽略">
          暂时忽略
        </button>
      </div>
    </div>
  )
}

export function AssetsPage({ params }: AssetsRouteState) {
  const q = params.get('q') ?? ''
  const statusParam = params.get('status') ?? 'inbox' // 默认只看收件箱
  const status = statusParam === 'all' ? '' : statusParam
  const kind = params.get('kind') ?? ''
  const tag = params.get('tag') ?? ''
  const source = params.get('source') ?? ''
  const level = params.get('level') ?? ''
  const page = Math.max(1, Number(params.get('page')) || 1)
  const selectedId = Number(params.get('selected')) || null

  const [searchText, setSearchText] = useState(q)
  const lastQ = useRef(q)
  const [items, setItems] = useState<AssetListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tags, setTags] = useState<{ name: string; count: number }[]>([])
  const [reloadKey, setReloadKey] = useState(0)
  const [settings, setSettings] = useState<SettingsResponse | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [notice, setNotice] = useState<{ tone: NoticeTone; text: string } | null>(null)
  const itemsRef = useRef<AssetListItem[]>([])
  itemsRef.current = items

  useEffect(() => {
    api.getSettings().then(setSettings).catch(() => setSettings(null))
  }, [])

  // 搜索框防抖后写回 URL，列表只跟随 URL 变化
  useEffect(() => {
    if (searchText === q) return
    const timer = window.setTimeout(() => navigate('/assets', { q: searchText || null, page: null }), 300)
    return () => window.clearTimeout(timer)
  }, [searchText, q])

  // 只在 URL 里的 q 真正变化时（后退 / 外部跳转）回填输入框
  useEffect(() => {
    if (lastQ.current === q) return
    lastQ.current = q
    setSearchText(q)
  }, [q])

  const fetchList = useCallback(() => {
    let cancelled = false
    setLoading(true)
    api
      .listAssets({ q, status, kind, tag, source, level, page, page_size: PAGE_SIZE })
      .then((res) => {
        if (cancelled) return
        setItems((prev) => (page > 1 ? [...prev, ...res.items] : res.items))
        setTotal(res.total)
        setError(null)
      })
      .catch((err: Error) => !cancelled && setError(describeError(err.message)))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
    // reloadKey 是手动刷新信号（同步后、资产变更后），不在函数体内使用
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, status, kind, tag, source, level, page, reloadKey])

  useEffect(fetchList, [fetchList])

  useEffect(() => {
    api.listTags().then(setTags).catch(() => setTags([]))
  }, [reloadKey])

  // 资产变动（详情页操作、同步任务）→ 刷新列表；侧栏计数由 App 自己监听同一事件
  useEffect(() => {
    const onChange = () => setReloadKey((k) => k + 1)
    window.addEventListener('dca:assets-changed', onChange)
    return () => window.removeEventListener('dca:assets-changed', onChange)
  }, [])

  const refresh = useCallback(() => setReloadKey((k) => k + 1), [])
  const flash = (tone: NoticeTone, text: string) => {
    setNotice({ tone, text })
    window.setTimeout(() => setNotice(null), 5000)
  }

  const syncNow = async () => {
    setSyncing(true)
    try {
      const run = await api.pollNow()
      flash(run.status === 'failed' ? 'err' : 'ok', run.message)
      refresh()
    } catch (err) {
      flash('err', describeError((err as Error).message))
    } finally {
      setSyncing(false)
    }
  }

  // 已读 / 归档后，在收件箱视图下自动跳到下一条待处理
  const handleStatusChange = (changed: AssetStatus) => {
    if (status !== 'inbox' || changed === 'inbox') return
    const next = itemsRef.current.find((item) => item.id !== selectedId)
    navigate('/assets', { selected: next ? String(next.id) : null })
  }

  const handleDeleted = (deletedId: number) => {
    const remaining = itemsRef.current.filter((item) => item.id !== deletedId)
    const next = remaining[0]
    navigate('/assets', { selected: next ? String(next.id) : null })
    refresh()
    notifyAssetsChanged()
  }

  const setParam = (key: string, value: string) => navigate('/assets', { [key]: value || null, page: null })

  const filtered = Boolean(q || kind || tag || source || level)
  const hasMore = items.length < total

  return (
    <div className="page page--assets">
      <header className="page__header">
        <h1>资产库</h1>
        <div className="page__tools">
          <button type="button" className="btn btn--primary" onClick={() => void syncNow()} disabled={syncing}>
            {syncing ? '正在同步…' : '立即同步'}
          </button>
          <a className="btn btn--link" href={api.exportUrl('json')} download title="导出全部资产">
            导出 JSON
          </a>
          <a className="btn btn--link" href={api.exportUrl('md')} download title="导出全部资产">
            导出 Markdown
          </a>
        </div>
      </header>
      <CliBanner onOpenSettings={() => navigate('/settings', {})} />
      <form className="filters" role="search" onSubmit={(e) => e.preventDefault()}>
        <label className="field field--grow">
          搜索
          <input
            type="search"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="标题、转写、作者、笔记"
          />
        </label>
        <label className="field">
          状态
          <select value={statusParam} onChange={(e) => setParam('status', e.target.value)}>
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          层级
          <select value={level} onChange={(e) => setParam('level', e.target.value)}>
            <option value="">全部层级</option>
            {LEVEL_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          类型
          <select value={kind} onChange={(e) => setParam('kind', e.target.value)}>
            {KIND_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          来源
          <select value={source} onChange={(e) => setParam('source', e.target.value)}>
            {SOURCE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          标签
          <select value={tag} onChange={(e) => setParam('tag', e.target.value)}>
            <option value="">全部标签</option>
            {tags.map((t) => (
              <option key={t.name} value={t.name}>
                {t.name}（{t.count}）
              </option>
            ))}
          </select>
        </label>
      </form>
      <div className="page__split">
        <section className="page__list" aria-label="资产列表" aria-busy={loading}>
          <AssetList
            items={items}
            total={total}
            selectedId={selectedId}
            loading={loading}
            error={error}
            filtered={filtered}
            onSelect={(id) => navigate('/assets', { selected: String(id) })}
            onRetry={refresh}
            onClearFilters={() => navigate('/assets', { q: null, kind: null, tag: null, source: null, level: null, status: null, page: null })}
            onLoadMore={hasMore ? () => navigate('/assets', { page: String(page + 1) }) : null}
          />
        </section>
        <section className="page__detail" aria-label="资产详情">
          <AssetDetail
            assetId={selectedId}
            settings={settings}
            onChanged={refresh}
            onStatusChange={handleStatusChange}
            onDeleted={handleDeleted}
          />
        </section>
      </div>
      <Toast message={notice?.text ?? ''} tone={notice?.tone ?? 'info'} />
    </div>
  )
}

