export const sections = {
  deployments: 'Deployments', analytics: 'Analytics', logs: 'Logs', monitoring: 'Monitoring',
}
export type Section = keyof typeof sections
export const tabs = {
  deployments: { deployments: 'Deployments', ci: 'CI' },
  analytics: { overview: 'Overview', pages: 'Pages & Referrers', countries: 'Countries', devices: 'Devices & Browsers' },
  logs: { requests: 'Request logs', errors: 'Errors', slow: 'Slow requests' },
  monitoring: { overview: 'Overview', performance: 'Performance', status: 'HTTP status', cache: 'Cache' },
}

export function tabLinks(section: Section): [string, string][] {
  return Object.entries(tabs[section]).map(([key, label], i) =>
    [label, '/ops/' + section + (i ? '?tab=' + key : '')])
}

const legacy: Record<string, string> = {
  projects: '/', ci: '/ops/deployments?tab=ci', traces: '/ops/logs?tab=slow',
  speed: '/ops/monitoring?tab=performance', observability: '/ops/monitoring?tab=status',
  firewall: '/security-events', cdn: '/ops/monitoring?tab=cache',
}

export function redirect(section: string, query: URLSearchParams) {
  const target = section === 'analytics' && query.get('tab') === 'requests'
    ? '/ops/monitoring' : Object.hasOwn(legacy, section) ? legacy[section] : null
  if (!target || target === '/') return target
  const [path, search] = target.split('?')
  const result = new URLSearchParams(search)
  for (const key of ['q', 'exact', 'status', 'offset', 'cache', 'until']) {
    if (query.has(key)) result.set(key, query.get(key)!)
  }
  return path + (result.size ? '?' + result : '')
}

export function logLink(view: string, query: URLSearchParams, label: string, cache: string | null, until: number) {
  const p = new URLSearchParams()
  for (const key of ['q', 'exact', 'status']) {
    if (query.has(key)) p.set(key, query.get(key)!)
  }
  if (view === 'status') p.set('status', label)
  else {
    p.set('q', label)
    p.set('exact', '1')
  }
  if (cache !== null) p.set('cache', cache)
  p.set('until', String(until))
  return '/ops/logs?' + p
}
