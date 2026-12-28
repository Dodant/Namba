import assert from 'node:assert/strict'
import test from 'node:test'
import { logLink, redirect, sections, tabLinks } from './operations.ts'

test('four sections and redirects keep old bookmarks usable', () => {
  assert.equal(Object.keys(sections).length, 4)
  assert.equal(tabLinks('monitoring').length, 4)
  assert.equal(redirect('traces', new URLSearchParams('status=500&slow=1')), '/ops/logs?tab=slow&status=500')
  assert.equal(redirect('analytics', new URLSearchParams('tab=requests')), '/ops/monitoring')
  assert.equal(redirect('firewall', new URLSearchParams()), '/security-events')
})

test('drill-down keeps the intersection of filters, including an absent cache header', () => {
  const query = new URLSearchParams('q=tags&status=500&offset=50')
  const params = (view: string, label: string, cache: string | null) =>
    Object.fromEntries(new URL(logLink(view, query, label, cache, 78), 'http://localhost').searchParams)
  assert.deepEqual(params('performance', 'GET /api/tags', null),
    { status: '500', q: 'GET /api/tags', exact: '1', until: '78' })
  assert.deepEqual(params('status', '500', null), { q: 'tags', status: '500', until: '78' })
  for (const cache of ['', 'public, max-age=31536000, immutable']) {
    assert.equal(params('cache', 'GET /assets/*', cache).cache, cache)
  }
})
