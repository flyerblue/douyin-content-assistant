import type { AssetListItem } from '../api/types'
import { KindBadge, SourceBadge, StatusBadge } from './Badge'
import { EmptyState, ErrorState, Spinner } from './States'
import { displayTitle, formatDateTime } from '../lib/format'

interface Props {
  items: AssetListItem[]
  total: number
  selectedId: number | null
  loading: boolean
  error: string | null
  onSelect: (id: number) => void
  onRetry: () => void
}

export function AssetList({ items, total, selectedId, loading, error, onSelect, onRetry }: Props) {
  if (error) return <ErrorState message={error} onRetry={onRetry} />
  if (loading && items.length === 0) return <Spinner label="正在加载资产" />
  if (items.length === 0)
    return (
      <EmptyState
        title="还没有匹配的资产"
        hint="在抖音里收藏一条视频，再到「触发」页点「立即检查」；或换个搜索词试试。"
      />
    )
  return (
    <div className="asset-list">
      <p className="asset-list__count muted" aria-live="polite">
        共 {total} 条
      </p>
      <ul className="asset-list__items" role="list">
        {items.map((item) => {
          const selected = item.id === selectedId
          return (
            <li key={item.id}>
              <button
                type="button"
                className={`asset-item ${selected ? 'asset-item--selected' : ''}`}
                aria-pressed={selected}
                onClick={() => onSelect(item.id)}
              >
                <span className="asset-item__title">{displayTitle(item.title, item.video_id)}</span>
                <span className="asset-item__meta muted">
                  {item.author_name || '未知作者'} · {formatDateTime(item.captured_at)}
                  {item.transcript_chars > 0 && ` · ${item.transcript_chars} 字`}
                </span>
                <span className="asset-item__badges">
                  <KindBadge kind={item.content_kind} />
                  <StatusBadge status={item.status} />
                  <SourceBadge source={item.source} />
                  {item.tags.slice(0, 3).map((tag) => (
                    <span key={tag} className="badge badge--outline">
                      #{tag}
                    </span>
                  ))}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
