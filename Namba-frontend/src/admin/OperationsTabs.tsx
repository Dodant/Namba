import { Link, useSearchParams } from 'react-router-dom'
import { tabs, type Section } from './operations'

export default function OperationsTabs({ section, active }: { section: Section; active: string }) {
  const [params] = useSearchParams()
  return <nav className="ops-tabs" aria-label="Views">
    {Object.entries(tabs[section]).map(([key, label]) => {
      const next = new URLSearchParams({ tab: key })
      const keep = section === 'analytics' ? ['days'] : section === 'monitoring' ? ['q', 'status'] : []
      for (const filter of keep) if (params.has(filter)) next.set(filter, params.get(filter)!)
      return <Link to={'/ops/' + section + '?' + next} key={key}
        aria-current={key === active ? 'page' : undefined}>{label}</Link>
    })}
  </nav>
}
