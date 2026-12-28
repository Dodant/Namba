import { fmtCount } from '../format'
import { useUi } from '../uiLocale'

export function Views({ count }: { count: number }) {
  const { locale, m } = useUi()
  return (
    <span className="entry-views" title={m.home.views}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" role="img" aria-label={m.home.views}>
        <path d="M2 12Q12 -4 22 12Q12 28 2 12Z" />
        <circle cx="12" cy="12" r="3" />
      </svg>
      {fmtCount(count, locale)}
    </span>
  )
}
