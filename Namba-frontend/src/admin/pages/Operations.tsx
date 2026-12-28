import { useEffect, useState } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { errorText } from '../../api'
import { adm, type Deployment, type Snapshot, type WorkflowRun } from '../api'
import { logLink, redirect, sections, tabs, type Section } from '../operations'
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

function Releases({ ci }: { ci: boolean }) {
  const [runs, setRuns] = useState<WorkflowRun[] | null>(null)
  const [deploys, setDeploys] = useState<Deployment[] | null>(null)
  const [err, fail] = useState('')
  const [refresh, reload] = useState(0)
  const retry = () => reload(v => v + 1)
  useEffect(() => {
    let live = true
    fail('')
    setRuns(null)
    setDeploys(null)
    const load = ci ? adm.runs().then(r => { if (live) setRuns(r) })
      : adm.deployments().then(r => { if (live) setDeploys(r) })
    load.catch(e => { if (live) fail(errorText(e)) })
    return () => { live = false }
  }, [ci, refresh])
  const cols = ci ? ['Run', 'Workflow result', 'Commit', 'Branch', 'Trigger', 'Started']
    : ['Deployment', 'Environment', 'GitHub status', 'Commit', 'Ref', 'Requested']
  return <div className="page">
    <Head title="Deployments" hint={ci
      ? 'Latest 30 Deploy workflow runs, including pull requests. Open a run to inspect checks and deployment steps.'
      : 'Serving revision comes from this server. GitHub production deployment records below include attempts that may have failed or rolled back.'}>
      <button className="btn" onClick={retry}>Refresh</button>
    </Head>
    <OperationsTabs section="deployments" active={ci ? 'ci' : 'deployments'} />
    {!ci && <RuntimeInfo key={refresh} />}
    <div className="ops-links">
      <a href={repo + '/actions/workflows/deploy.yml'}>Workflow runs on GitHub ↗</a>
      <span className="hash">GitHub history cached for 3 min</span>
    </div>
    <Fail msg={err} onRetry={retry} />
    {!err && !runs && !deploys && <Loading cols={cols} />}
    {(runs || deploys) && (!runs?.length && !deploys?.length ? <Empty>No records yet.</Empty> :
      <Table cols={cols}>
        {runs?.map(r => <tr key={r.id}>
          <td><a href={repo + '/actions/runs/' + r.id}>#{r.run_number} ↗</a></td>
          <td className={r.conclusion === 'failure' ? 'ops-error' : ''}>{r.conclusion ?? r.status}</td>
          <td><code>{r.head_sha.slice(0, 8)}</code></td><td>{r.head_branch}</td>
          <td>{r.event}</td><td>{date(r.created_at)}</td>
        </tr>)}
        {deploys?.map(d => <tr key={d.id}>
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
  overview: 'Origin traffic by route, including automated clients. Successful container health checks are left out.',
  performance: 'Server processing times by route, including response streaming. Browser rendering is excluded.',
  status: 'Responses by HTTP status. Select a code to inspect matching requests.',
  cache: 'Origin Cache-Control headers and response sizes. Select a row to inspect that policy.',
  security: 'Forbidden and rate-limited responses at the origin. These can include application permission checks.',
}

function Groups({ view, data }: { view: string; data: Snapshot }) {
  const [params] = useSearchParams()
  const cache = view === 'cache'
  const performance = view === 'performance'
  const measure = (r: Snapshot['groups'][number]) => performance ? r.p95 ?? 0 : cache ? r.bytes : r.count
  const peak = measure(data.groups[0]) || 1
  return <Table cols={[view === 'status' ? 'Status' : 'Route', ...(cache ? ['Cache-Control'] : []),
    'Requests', 'Bytes', 'Median', 'P95', performance ? 'Relative P95' : cache ? 'Volume' : 'Traffic']}>
    {data.groups.map(d => <tr key={JSON.stringify([d.label, d.cache])}>
      <td><Link to={logLink(view, params, d.label, d.cache, data.until)}>{d.label}</Link></td>
      {cache && <td>{d.cache || 'Not set'}</td>}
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

function Traffic({ section, view }: { section: 'security' | 'monitoring' | 'logs'; view: string }) {
  const [params] = useSearchParams()
  const { get, set } = useUrlFilters()
  const [data, setData] = useState<Snapshot | null>(null)
  const [err, fail] = useState('')
  const [refresh, reload] = useState(0)
  const security = section === 'security'
  const selected = get('status')
  const valid = security ? /^(403|429)$/ : view === 'errors' ? /^[45](\d\d)?$/ : /^[1-5](\d\d)?$/
  const status = valid.test(selected) ? selected : ''
  const query = new URLSearchParams({ view, status, q: get('q'), exact: get('exact') === '1' ? '1' : '0' })
  for (const k of ['offset', 'until', 'cache']) if (params.has(k)) query.set(k, get(k))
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

  const classes = security ? [] : view === 'errors' ? ['4','5'] : ['1','2','3','4','5']
  const codes = new Set((data?.codes ?? []).map(String))
  if (status.length === 3) codes.add(status)
  const total = data?.total
  return <div className="page">
    <Head title={security ? 'Security events' : sections[section]} hint={hints[view]}>
      <button className="btn" onClick={retry}>Refresh</button>
    </Head>
    {security ? <div className="ops-links">
      <Link className="btn" to="/blocks">Manage blocked clients</Link>
      <Link className="btn" to="/abuse">Review spam & abuse</Link>
    </div> : <OperationsTabs section={section} active={view} />}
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
    </div>
    {(params.has('cache') || params.has('until') || get('exact')) && <div className="ops-links">
      {params.has('cache') && <span>Cache-Control · {get('cache') || 'Not set'}</span>}
      {get('exact') && <span>Exact route</span>}
      {params.has('until') && <span>Through request #{get('until')}</span>}
      <button className="btn small" onClick={() => set({ cache: null, until: null, exact: null, q: null, status: null })}>Clear filters</button>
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
        ? <Groups data={data} view={view} /> : <Requests data={data} timing={view === 'slow'} />}
    </>}
  </div>
}

export default function Operations() {
  const { section } = useParams()
  const [params] = useSearchParams()
  if (!section) return <Traffic section="security" view="security" />
  const target = redirect(section, params)
  if (target) return <Navigate to={target} replace />
  if (!Object.hasOwn(sections, section)) return <Navigate to="/" replace />
  const keys = Object.keys(tabs[section as Section])
  const tab = params.get('tab') ?? ''
  const view = keys.includes(tab) ? tab : keys[0]
  if (section === 'analytics') return <Audience tab={view} />
  if (section === 'deployments') return <Releases key={view} ci={view === 'ci'} />
  return <Traffic key={view} section={section === 'logs' ? 'logs' : 'monitoring'} view={view} />
}
