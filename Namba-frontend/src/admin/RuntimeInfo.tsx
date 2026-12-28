import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { adm, type Runtime } from './api'
import { errorText } from '../api'
import { Fail } from './ui'

export default function RuntimeInfo({ dashboard = false }: { dashboard?: boolean }) {
  const [info, setInfo] = useState<Runtime | null>(null)
  const [err, fail] = useState('')
  function load() {
    fail('')
    adm.runtime().then(setInfo, e => fail(errorText(e)))
  }
  useEffect(load, [])
  if (err) return <Fail msg={err} onRetry={load} />
  if (!info) return null
  return <div className="pulse ops-runtime">
    <strong>Namba</strong>
    <span className="fig"><b>{info.revision.slice(0, 8) || 'Unversioned'}</b><span>Serving revision</span></span>
    <span className="fig"><b>{Math.floor(info.uptime / 3600)}h {Math.floor(info.uptime / 60) % 60}m</b><span>Process uptime</span></span>
    {info.run && <a href={'https://github.com/Dodant/Namba/actions/runs/' + info.run}>Build #{info.run} ↗</a>}
    {dashboard && <>
      <a href="/">Wiki ↗</a><a href="https://github.com/Dodant/Namba">Repository ↗</a>
      <Link to="/ops/deployments">Deployments</Link><Link to="/ops/analytics">Analytics</Link>
    </>}
  </div>
}
