import { useEffect, useState } from 'react'

// 后端用静态文件托管页面，没有 SPA 回退，所以路由放在 hash 里：#/assets?status=inbox&q=…
export type RoutePath = '/assets' | '/jobs' | '/triggers' | '/settings'

export interface Route {
  path: RoutePath
  params: URLSearchParams
}

const VALID: RoutePath[] = ['/assets', '/jobs', '/triggers', '/settings']

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#/, '') || '/'
  const [pathPart, queryPart = ''] = raw.split('?')
  const path = (VALID.includes(pathPart as RoutePath) ? pathPart : '/assets') as RoutePath
  return { path, params: new URLSearchParams(queryPart) }
}

export function buildHash(path: RoutePath, params: URLSearchParams): string {
  const text = params.toString()
  return `#${path}${text ? `?${text}` : ''}`
}

export function navigate(path: RoutePath, changes: Record<string, string | null>): void {
  const current = parseHash(window.location.hash)
  const params = path === current.path ? new URLSearchParams(current.params) : new URLSearchParams()
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === '') params.delete(key)
    else params.set(key, value)
  }
  const next = buildHash(path, params)
  if (window.location.hash !== next) window.location.hash = next
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
