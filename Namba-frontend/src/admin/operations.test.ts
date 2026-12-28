import assert from 'node:assert/strict'
import test from 'node:test'
import { logLink, sections, tabLinks } from './operations.ts'

test('only the sections with several views have tab links', () => {
  assert.deepEqual(Object.keys(sections).filter(s => tabLinks(s as keyof typeof sections)), ['analytics', 'logs'])
  assert.deepEqual(tabLinks('logs')?.map(([, url]) => url), ['/ops/logs', '/ops/logs?tab=errors', '/ops/logs?tab=slow'])
})

test('drill-down narrows to one route and keeps the status filter', () => {
  const query = new URLSearchParams('q=tags&status=500&offset=50&sort=p95')
  assert.deepEqual(
    Object.fromEntries(new URL(logLink(query, 'GET /api/tags', 78), 'http://localhost').searchParams),
    { status: '500', q: 'GET /api/tags', exact: '1', until: '78' })
})
