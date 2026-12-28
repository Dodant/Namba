export const sections = {
  deployments: 'Deployments', analytics: 'Analytics', logs: 'Logs', monitoring: 'Monitoring',
}
export type Section = keyof typeof sections
/** Only the sections with more than one view. The first tab is the default. */
export const tabs = {
  analytics: { overview: 'Overview', pages: 'Pages & Referrers', countries: 'Countries', devices: 'Devices & Browsers' },
  logs: { requests: 'Request logs', errors: 'Errors', slow: 'Slow requests' },
}

export function tabLinks(section: Section): [string, string][] | undefined {
  if (section !== 'analytics' && section !== 'logs') return
  return Object.entries(tabs[section]).map(([key, label], i) =>
    [label, '/ops/' + section + (i ? '?tab=' + key : '')])
}

export function logLink(query: URLSearchParams, route: string, until: number) {
  const p = new URLSearchParams({ q: route, exact: '1', until: String(until) })
  if (query.has('status')) p.set('status', query.get('status')!)
  return '/ops/logs?' + p
}
