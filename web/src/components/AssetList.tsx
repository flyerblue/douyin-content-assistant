import type { AssetListItem } from '../api/types'
import { KindBadge, LevelBadge, StatusBadge } from './Badge'
import { EmptyState, ErrorState, Spinner } from './States'
import { displayTitle, formatDateTime } from '../lib/format'

interface Props {
  items: AssetListItem[]
  total: number
  selectedId: number | null
  loading: boolean
  error: string | null
  filtered: boolean
  onSelect: (id: number) => void
  onRetry: () => void
  onClearFilters: () => void
  onLoadMore: (() => void) | null
}

export function AssetList({
  items,
  total,
  selectedId,
  loading,
  error,
  filtered,
  onSelect,
  onRetry,
  onClearFilters,
  onLoadMore,
}: Props) {
  if (error) return <ErrorState message={error} onRetry={onRetry} />
  if (loading && items.length === 0) return <Spinner label="正在加载资产" />
  if (items.length === 0)
    return (
      <EmptyState
        title={filtered ? '没有符合筛选条件的资产' : '还没有资产'}
        hint={
          filtered
            ? '换个搜索词或筛选条件试试。'
            : '在抖音里收藏一条视频，再点右上角「立即同步」；评论 bc / jx / zl 开头的句子也能触发。'
        }
        action={
          filtered ? (
            <button type="button" className="btn" onClick={onClearFilters}>
              清空筛选
            </button>
          ) : undefined
        }
      />
    )
  return (
    <div className="asset-list">
      <p className="asset-list__count muted" aria-live="polite">
        共 {total} 条{items.length < total ? `，已显示 ${items.length} 条` : ''}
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
                  {SOURCE_LABELS_SHORT[item.source]} · {item.author_name || '未知作者'} · {formatDateTime(item.captured_at)}
                  {item.transcript_chars > 0 && ` · ${item.transcript_chars} 字`}
                </span>
                <span className="asset-item__badges">
                  <LevelBadge level={item.level} />
                  <KindBadge kind={item.content_kind} />
                  <StatusBadge status={item.status} />
                  {item.distill_status === 'running' || item.distill_status === 'queued' ? (
                    <span className="badge badge--accent">蒸馏中</span>
                  ) : item.distill_status === 'done' ? (
                    <span className="badge badge--ok">已蒸馏</span>
                  ) : null}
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
      {onLoadMore && (
        <button type="button" className="btn btn--block" onClick={onLoadMore}>
          加载更多
        </button>
      )}
    </div>
  )
}

const SOURCE_LABELS_SHORT: Record<string, string> = { favorite: '收藏', like: '点赞', comment: '评论' }
