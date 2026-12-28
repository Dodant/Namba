import OperationsTabs from '../OperationsTabs'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorText } from '../../api'
import { adm, type Analytics, type AudienceGroup, type Metrics } from '../api'
import { useUrlFilters } from '../state'
import { Fail, Head, Loading } from '../ui'
import '../audience.css'

const labels = { visitors: 'Visitors', views: 'Page views', bounce: 'Bounce rate' }
const groups = {
  country: 'Countries', device: 'Devices', browser: 'Browsers',
  os: 'Operating systems', page: 'Pages', source: 'Referrers',
}
const regions = new Intl.DisplayNames(['en'], { type: 'region' })
const monthDay = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
type Metric = keyof Metrics
const format = (n: number | null, key: Metric) =>
  n == null ? '—' : n.toLocaleString() + (key === 'bounce' ? '%' : '')

function Change({ data, metric }: { data: Analytics; metric: Metric }) {
  const now = data.current[metric]
  const prev = data.previous[metric]
  if (now === null || prev === null || (metric !== 'bounce' && !prev)) return null
  const diff = Number((metric === 'bounce' ? now - prev : (now / prev - 1) * 100).toFixed(1))
  const good = metric === 'bounce' ? diff < 0 : diff > 0
  return <small className={diff ? good ? 'gain' : 'loss' : ''} title={'Previous period: ' + format(prev, metric)}>
    {diff > 0 && '+'}{diff}{metric === 'bounce' ? ' pp' : '%'}
  </small>
}

function Trend({ data, metric }: { data: Analytics; metric: Metric }) {
  const [hover, setHover] = useState<number | null>(null)
  const points = data.trend
  const peak = metric === 'bounce' ? 100 : 4 * Math.ceil(Math.max(1, ...points.map(p => p[metric] ?? 0)) / 4)
  const x = (i: number) => i * 100 / (points.length - 1)
  const y = (i: number) => 100 - (points[i][metric] ?? 0) / peak * 100
  const last = points.length - 1
  const current = hover ?? last
  const path = points.map((p, i) => p[metric] === null ? '' :
    (i && points[i - 1][metric] !== null ? 'L' : 'M') + x(i) + ',' + y(i))
  return <div className="web-trend">
    <div className="web-readout" aria-live="polite">
      {monthDay.format(new Date(points[current].day))} · {format(points[current][metric], metric)} {labels[metric].toLowerCase()}
    </div>
    <div className="web-plot" onPointerLeave={() => setHover(null)}>
      {[0, 1, 2, 3, 4].map(n =>
        <div className="web-gridline" key={n} style={{ bottom: n * 25 + '%' }}>
          <span>{format(peak * n / 4, metric)}</span>
        </div>)}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {metric !== 'bounce' && <path d={path.join(' ') + ' L100,100 L0,100 Z'} fill="currentColor" opacity=".11" />}
        <path d={path.slice(0, last).join(' ')} />
        {path[last].startsWith('L') && <path d={'M' + x(last - 1) + ',' + y(last - 1) + path[last]} strokeDasharray="5 5" />}
      </svg>
      {points.map((p, i) => (
        <button key={p.day} type="button" style={{ left: x(i) + '%', width: 100 / last + '%' }}
          aria-label={p.day + ', ' + format(p[metric], metric)}
          onPointerEnter={() => setHover(i)} onClick={() => setHover(i)}
          onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
          {p[metric] !== null && (metric === 'bounce' || i === current) &&
            <i style={{ top: y(i) + '%' }} />}
          {(i === 0 || i === last || i % Math.ceil(last / 4) === 0 && last - i > last / 6) &&
            <span>{monthDay.format(new Date(p.day))}</span>}
        </button>
      ))}
    </div>
  </div>
}

function Ranking({ data, group, by }: {
  data: Analytics; group: AudienceGroup; by: 'visitors' | 'views'
}) {
  const items = data.groups[group]
  const total = data.current[by]
  return <section className="web-card">
    <h2>{groups[group]}<span>{labels[by]}</span></h2>
    <div className="web-list">
      {!items.length && <p>No page views in this period.</p>}
      {items.map(item => {
        const country = group === 'country' && /^[A-Z]{2}$/.test(item.label)
        const pct = total ? item[by] * 100 / total : 0
        return <div key={item.label} className="web-rank">
          <i style={{ width: pct + '%' }} />
          <span>{country ? <><b>{item.label}</b>{regions.of(item.label)}</> : item.label}</span>
          <small>{pct.toFixed(1)}%</small><strong>{item[by].toLocaleString()}</strong>
        </div>
      })}
    </div>
  </section>
}

const breakdowns: Record<string, AudienceGroup[]> = {
  overview: ['country', 'device', 'browser', 'os', 'page', 'source'],
  pages: ['page', 'source'], countries: ['country'], devices: ['device', 'browser', 'os'],
}

export default function Audience({ tab }: { tab: string }) {
  const { get, set } = useUrlFilters()
  const days = [7, 14, 30].includes(Number(get('days'))) ? Number(get('days')) : 7
  const [metric, select] = useState<Metric>('visitors')
  const by = metric === 'views' ? 'views' : 'visitors'
  const [data, setData] = useState<Analytics | null>(null)
  const [error, fail] = useState('')
  const [version, refresh] = useState(0)
  const retry = () => refresh(v => v + 1)
  useEffect(() => {
    let live = true
    fail('')
    setData(null)
    adm.analytics(days, by).then(result => { if (live) setData(result) },
      e => { if (live) fail(errorText(e)) })
    return () => { live = false }
  }, [days, version, by])

  return <div className="page web">
    <Head title="Analytics" tally={data && data.active + ' active in the last 5 min'}>
      <Link className="btn" to="/ops/monitoring">Origin requests</Link>
      <div className="web-period">
        <select className="btn" aria-label="Period" value={days} onChange={e => set({ days: e.target.value })}>
          {[7, 14, 30].map(n => <option key={n} value={n}>Last {n} days</option>)}
        </select>
      </div>
      <button className="btn" onClick={retry}>Refresh</button>
    </Head>
    <OperationsTabs section="analytics" active={tab} />
    <Fail msg={error} onRetry={retry} />
    {!error && !data && <Loading cols={['Web analytics']} />}
    {data && <>
      <section className="web-summary">
        <div className="web-tabs">
          {(Object.keys(labels) as Metric[]).map(k =>
            <button key={k} aria-pressed={k === metric} onClick={() => select(k)}>
              {labels[k]}
              <span>{format(data.current[k], k)}<Change data={data} metric={k} /></span>
            </button>)}
        </div>
        {data.current.views ? <Trend key={metric} data={data} metric={metric} /> :
          <p className="empty">No public wiki page views recorded in this period.</p>}
      </section>
      <p className="web-note">UTC · Today is partial. Changes compare the preceding {days} days.
        A bounce is a single page view in a session. Sessions expire after 30 minutes of inactivity.</p>
      <div className={tab === 'countries' ? 'web-countries' : 'web-cards'}>
        {breakdowns[tab].map(group =>
          <Ranking key={group} data={data} group={group} by={by} />)}
      </div>
      <p className="web-note">Public wiki only · Visitors are estimated by browser cookie or network and browser.
        A visitor can appear in multiple rows. Top 100 per group by {labels[by].toLowerCase()}.
        Devices, browsers and operating systems are inferred. IP geolocation by <a href="https://db-ip.com/">DB-IP</a>.</p>
    </>}
  </div>
}
