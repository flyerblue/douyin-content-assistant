import type { AssetDetail, AssetListItem } from '../api/types'

export function makeItem(overrides: Partial<AssetListItem> = {}): AssetListItem {
  return {
    id: 1,
    video_id: '7714745161825226019',
    source: 'favorite',
    title: '世界想象史：赛博朋克',
    description: '',
    author_name: '学院派Academia',
    author_unique_id: 'demo0',
    cover_url: '',
    share_url: 'https://www.iesdouyin.com/share/video/7714745161825226019/',
    published_at: 1796263200,
    captured_at: new Date(2026, 11, 4, 19, 30).getTime(),
    content_kind: 'content',
    status: 'inbox',
    level: 'parse',
    transcript_chars: 25928,
    has_markdown: true,
    distill_status: 'none',
    stats: { digg: 18929 },
    updated_at: 0,
    tags: ['科技'],
    ...overrides,
  }
}

export function makeDetail(overrides: Partial<AssetDetail> = {}): AssetDetail {
  return {
    ...makeItem(),
    caption: '',
    transcript: '赛博朋克的核心是对权力与技术关系的追问。',
    markdown_path: 'C:/data/assets/1.md',
    distill: '',
    notes: '',
    ...overrides,
  }
}
