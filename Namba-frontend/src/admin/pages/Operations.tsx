import { useEffect, useState } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { errorText } from '../../api'
import { adm, type Deployment, type Snapshot } from '../api'
import { logLink, sections, tabs } from '../operations'
import { useUrlFilters } from '../state'
import { Empty, Fail, Head, Loading, Table } from '../ui'
import OperationsTabs from '../OperationsTabs'
import RuntimeInfo from '../RuntimeInfo'
import Audience from './Audience'

const repo = 'https://github.com/Dodant/Namba'
const date = (at: number | string) => new Date(at).toLocaleString()
const ms = (value: number | null) => value === null ? '—' : value + ' ms'

function DeploymentStatus({ id }: { id: number }) {
  const [result, setResult] = useState<Awaited<ReturnType<typeof adm.deploymentStatus>> | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState('')
  async function check() {
    setBusy(true)
    fail('')
    try {
      setResult(await adm.deploymentStatus(id))
    } catch (e) {
      fail(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  if (result) return <>
    {result.run ? <a href={repo + '/actions/runs/' + result.run}>{result.state} ↗</a> : result.state}
    {result.serving && <span className="badge ok">Serving</span>}
  </>
  return <>
    <button className="btn small" onClick={check} disabled={busy}>
      {busy ? 'Checking…' : error ? 'Retry' : 'Check status'}
    </button>
    {error && <span className="ops-error" role="alert">{error}</span>}
  </>
}

function Releases() {
  const [deploys, setDeploys] = useState<Deployment[] | null>(null)
  const [err, fail] = useState('')
  const [refresh, reload] = useState(0)
  const retry = () => reload(v => v + 1)
  useEffect(() => {
    let live = true
    fail('')
    setDeploys(null)
    adm.deployments().then(r => { if (live) setDeploys(r) },
      e => { if (live) fail(errorText(e)) })
    return () => { live = false }
  }, [refresh])
  const cols = ['Deployment', 'Environment', 'GitHub status', 'Commit', 'Ref', 'Requested']
  return <div className="page">
    <Head title="Deployments" hint="Serving revision comes from this server. GitHub production deployment records below include attempts that may have failed or rolled back.">
      <button className="btn" onClick={retry}>Refresh</button>
    </Head>
    <RuntimeInfo key={refresh} />
    <div className="ops-links">
      <a href={repo + '/actions/workflows/deploy.yml'}>Workflow runs on GitHub ↗</a>
      <span className="hash">GitHub history cached for 3 min</span>
    </div>
    <Fail msg={err} onRetry={retry} />
    {!err && !deploys && <Loading cols={cols} />}
    {deploys && (!deploys.length ? <Empty>No records yet.</Empty> :
      <Table cols={cols}>
        {deploys.map(d => <tr key={d.id}>
          <td>#{d.id}</td><td>{d.environment}</td><td><DeploymentStatus id={d.id} /></td>
          <td><a href={repo + '/commit/' + d.sha}>{d.sha.slice(0, 8)} ↗</a></td>
          <td>{d.ref}</td><td>{date(d.created_at)}</td>
        </tr>)}
      </Table>)}
  </div>
}

const hints: Record<string, string> = {
  requests: 'Completed HTTP requests. Route templates hide input values and query strings.',
  errors: 'Client and server errors (4xx and 5xx).',
  slow: 'Slowest requests first. Headers measures time to response headers. Remaining includes streaming.',
  overview: 'Origin traffic by route, including automated clients. Times include response streaming, not browser rendering.',
}

function Groups({ data }: { data: Snapshot }) {
  const [params] = useSearchParams()
  const slow = params.get('sort') === 'p95'
  const measure = (r: Snapshot['groups'][number]) => slow ? r.p95 ?? 0 : r.count
  // the API answers in request order, and with every group
  const groups = slow ? data.groups.toSorted((a, b) => measure(b) - measure(a)) : data.groups
  const peak = measure(groups[0]) || 1
  return <Table cols={['Route', 'Requests', 'Bytes', 'Median', 'P95', slow ? 'Relative P95' : 'Traffic']}>
    {groups.map(d => <tr key={d.label}>
      <td><Link to={logLink(params, d.label, data.until)}>{d.label}</Link></td>
      <td>{d.count}</td><td>{d.bytes.toLocaleString()}</td>
      <td>{ms(d.median)}</td><td>{ms(d.p95)}</td>
      <td><span className="ops-track"><i style={{ width: (100 * measure(d) / peak) + '%' }} /></span></td>
    </tr>)}
  </Table>
}

function Requests({ data, timing }: { data: Snapshot; timing: boolean }) {
  const { set } = useUrlFilters()
  const { offset, total, rows, until } = data
  const move = (n: number) => set({ offset: String(n), until: String(until) })
  return <>
    <Table cols={['Started', 'Request', 'Status', 'Method', 'Route', 'Bytes',
      ...(timing ? ['Headers', 'Remaining'] : []), 'Total', 'Cache-Control']}>
      {rows.map(r => <tr key={r.id}>
        <td>{date(r.at)}</td><td>#{r.id}</td>
        <td className={r.status >= 400 ? 'ops-error' : ''}>{r.status}</td>
        <td>{r.method}</td><td><code>{r.route}</code></td><td>{r.size.toLocaleString()}</td>
        {timing && <><td>{ms(r.headers_ms)}</td>
          <td>{ms(r.headers_ms === null ? null : Number((r.ms - r.headers_ms).toFixed(2)))}</td></>}
        <td>{ms(r.ms)}</td><td>{r.cache || 'Not set'}</td>
      </tr>)}
    </Table>
    <div className="ops-links">
      <button className="btn" disabled={!offset} onClick={() => move(Math.max(0, offset - 50))}>Previous</button>
      <span>{offset + 1}–{offset + rows.length} of {total.count}</span>
      <button className="btn" disabled={offset + rows.length >= total.count} onClick={() => move(offset + 50)}>Next</button>
    </div>
  </>
}

function Traffic({ section, view }: { section: 'monitoring' | 'logs'; view: string }) {
  const [params] = useSearchParams()
  const { get, set } = useUrlFilters()
  const [data, setData] = useState<Snapshot | null>(null)
  const [err, fail] = useState('')
  const [refresh, reload] = useState(0)
  const selected = get('status')
  const valid = view === 'errors' ? /^[45](\d\d)?$/ : /^[1-5](\d\d)?$/
  const status = valid.test(selected) ? selected : ''
  const query = new URLSearchParams({ view, status, q: get('q'), exact: get('exact') === '1' ? '1' : '0' })
  for (const k of ['offset', 'until']) if (params.has(k)) query.set(k, get(k))
  const search = query.toString()
  const retry = () => {
    if (params.has('until')) set({ until: null })
    else reload(v => v + 1)
  }
  useEffect(() => {
    let live = true
    setData(null)
    fail('')
    const timer = setTimeout(() => {
      adm.operations(search).then(result => { if (live) setData(result) },
        e => { if (live) fail(errorText(e)) })
    }, 100)
    return () => { live = false; clearTimeout(timer) }
  }, [search, refresh])

  const classes = view === 'errors' ? ['4','5'] : ['1','2','3','4','5']
  const codes = new Set((data?.codes ?? []).map(String))
  if (status.length === 3) codes.add(status)
  const total = data?.total
  return <div className="page">
    <Head title={sections[section]} hint={hints[view]}>
      <button className="btn" onClick={retry}>Refresh</button>
    </Head>
    {section === 'logs' && <OperationsTabs section="logs" active={view} />}
    <div className="bar">
      <div className="field grow"><label htmlFor="ops-query">Filter</label>
        <input id="ops-query" type="search" placeholder="Method or route" value={get('q')}
          onChange={e => set({ q: e.target.value, exact: null, until: null }, { replace: true })} /></div>
      <div className="field"><label htmlFor="ops-status">Status</label>
        <select id="ops-status" value={status} onChange={e => set({ status: e.target.value, until: null })}>
          <option value="">All</option>
          {classes.map(n => <option key={n} value={n}>{n}xx</option>)}
          {[...codes].map(n => <option key={n}>{n}</option>)}
        </select></div>
      {section === 'monitoring' && <div className="field"><label htmlFor="ops-sort">Sort by</label>
        <select id="ops-sort" value={get('sort') === 'p95' ? 'p95' : ''} onChange={e => set({ sort: e.target.value })}>
          <option value="">Requests</option>
          <option value="p95">P95</option>
        </select></div>}
    </div>
    {(params.has('until') || get('exact')) && <div className="ops-links">
      {get('exact') && <span>Exact route</span>}
      {params.has('until') && <span>Through request #{get('until')}</span>}
      <button className="btn small" onClick={() => set({ until: null, exact: null, q: null, status: null })}>Clear filters</button>
    </div>}
    <Fail msg={err} onRetry={retry} />
    {!data && !err && <Loading cols={['Requests']} rows={4} />}
    {data && total && <>
      <div className="pulse">
        {[[total.count, 'Requests'], [total.errors, '5xx'], [ms(total.median), 'Median'],
          [ms(total.p95), 'P95'], [total.bytes.toLocaleString(), 'Bytes']].map(([value, label]) =>
          <span key={label} className="fig"><b className="num">{value}</b><span>{label}</span></span>)}
      </div>
      <p className="hash">Last {data.days} days · up to {data.capacity.toLocaleString()} requests · successful health checks excluded</p>
      {!total.count ? <Empty>No matching requests.</Empty> : section === 'monitoring'
        ? <Groups data={data} /> : <Requests data={data} timing={view === 'slow'} />}
    </>}
  </div>
}

export default function Operations() {
  const { section } = useParams()
  const [params] = useSearchParams()
  if (section === 'deployments') return <Releases />
  if (section === 'monitoring') return <Traffic section="monitoring" view="overview" />
  if (section !== 'analytics' && section !== 'logs') return <Navigate to="/" replace />
  const keys = Object.keys(tabs[section])
  const tab = params.get('tab') ?? ''
  const view = keys.includes(tab) ? tab : keys[0]
  if (section === 'analytics') return <Audience tab={view} />
  return <Traffic key={view} section="logs" view={view} />
}
