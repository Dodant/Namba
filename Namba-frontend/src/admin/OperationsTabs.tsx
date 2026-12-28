import { Link, useSearchParams } from 'react-router-dom'
import { tabs } from './operations'

export default function OperationsTabs({ section, active }: { section: keyof typeof tabs; active: string }) {
  const [params] = useSearchParams()
  return <nav className="ops-tabs" aria-label="Views">
    {Object.entries(tabs[section]).map(([key, label]) => {
      const next = new URLSearchParams({ tab: key })
      if (section === 'analytics' && params.has('days')) next.set('days', params.get('days')!)
      return <Link to={'/ops/' + section + '?' + next} key={key}
        aria-current={key === active ? 'page' : undefined}>{label}</Link>
    })}
  </nav>
}
