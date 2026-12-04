import { useEffect, useRef, useState } from 'react'
import type { AssetListItem } from '../api/types'
import { api } from '../api/client'
import { AssetList } from '../components/AssetList'
import { AssetDetail } from '../components/AssetDetail'
import { navigate } from '../lib/router'

const KIND_OPTIONS = [
  { value: '', label: '全部类型' },
  { value: 'content', label: '内容' },
  { value: 'visual', label: '纯画面' },
  { value: 'unknown', label: '未分类' },
]
const STATUS_OPTIONS = [
  { value: '', label: '全部状态' },
  { value: 'inbox', label: '收件箱' },
  { value: 'read', label: '已读' },
  { value: 'archived', label: '归档' },
]
const SOURCE_OPTIONS = [
  { value: '', label: '全部来源' },
  { value: 'favorite', label: '收藏' },
  { value: 'like', label: '点赞' },
  { value: 'comment', label: '评论' },
]

export interface AssetsRouteState {
  params: URLSearchParams
}

export function AssetsPage({ params }: AssetsRouteState) {
  const q = params.get('q') ?? ''
  const status = params.get('status') ?? ''
  const kind = params.get('kind') ?? ''
  const tag = params.get('tag') ?? ''
  const source = params.get('source') ?? ''
  const selectedId = Number(params.get('selected')) || null

  const [searchText, setSearchText] = useState(q)
  const lastQ = useRef(q)
  const [items, setItems] = useState<AssetListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tags, setTags] = useState<{ name: string; count: number }[]>([])
  const [reloadKey, setReloadKey] = useState(0)

  // 搜索框防抖后写回 URL，列表只跟随 URL 变化
  useEffect(() => {
    if (searchText === q) return
    const timer = window.setTimeout(() => navigate('/assets', { q: searchText || null, page: null }), 300)
    return () => window.clearTimeout(timer)
  }, [searchText, q])

  // 只在 URL 里的 q 真正变化时（后退 / 外部跳转）回填输入框；用户输入时不能反向清空
  useEffect(() => {
    if (lastQ.current === q) return
    lastQ.current = q
    setSearchText(q)
  }, [q])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    api
      .listAssets({ q, status, kind, tag, source, page_size: 100 })
      .then((res) => {
        if (cancelled) return
        setItems(res.items)
        setTotal(res.total)
        setError(null)
      })
      .catch((err: Error) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [q, status, kind, tag, source, reloadKey])

  useEffect(() => {
    api.listTags().then(setTags).catch(() => setTags([]))
  }, [reloadKey])

  const refresh = () => setReloadKey((k) => k + 1)

  return (
    <div className="page page--assets">
      <header className="page__header">
        <h1>资产库</h1>
        <div className="page__tools">
          <a className="btn btn--link" href={api.exportUrl('json')} download>
            导出 JSON
          </a>
          <a className="btn btn--link" href={api.exportUrl('md')} download>
            导出 Markdown
          </a>
        </div>
      </header>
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
          <select value={status} onChange={(e) => navigate('/assets', { status: e.target.value || null, page: null })}>
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          类型
          <select value={kind} onChange={(e) => navigate('/assets', { kind: e.target.value || null, page: null })}>
            {KIND_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          来源
          <select value={source} onChange={(e) => navigate('/assets', { source: e.target.value || null, page: null })}>
            {SOURCE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          标签
          <select value={tag} onChange={(e) => navigate('/assets', { tag: e.target.value || null, page: null })}>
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
        <section className="page__list" aria-label="资产列表">
          <AssetList
            items={items}
            total={total}
            selectedId={selectedId}
            loading={loading}
            error={error}
            onSelect={(id) => navigate('/assets', { selected: String(id) })}
            onRetry={refresh}
          />
        </section>
        <section className="page__detail" aria-label="资产详情">
          <AssetDetail assetId={selectedId} onChanged={refresh} />
        </section>
      </div>
    </div>
  )
}
