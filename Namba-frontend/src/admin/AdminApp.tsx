import { useCallback, useEffect, useRef, useState } from 'react'
import {
  BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate,
} from 'react-router-dom'
import { adm, type Stats, type Who } from './api'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Content from './pages/Content'
import Entry from './pages/Entry'
import Requests from './pages/Requests'
import Reports from './pages/Reports'
import Abuse from './pages/Abuse'
import Blocks from './pages/Blocks'
import Origins from './pages/Origins'
import Comments from './pages/Comments'
import Log from './pages/Log'
import Plugin from './pages/Plugin'
import Operators from './pages/Operators'
import NavIcon, { type IconName } from './NavIcon'
import { sections, tabLinks, type Section } from './operations'
import Operations from './pages/Operations'

/** Every page in the panel, in the order the rail lists them.

    One list, and the rail is drawn from it, so a page cannot exist without
    appearing here or appear here without existing. `tally` names the field of
    `stats` whose count belongs beside it: the dashboard says these numbers too,
    but this is where an operator goes to act on them, and a queue you have to
    open to discover is empty is a queue you stop opening. */
type Item = {
  to: string; label: string; group: string; icon: IconName; tally?: keyof Stats
  shortcuts?: [string, string][]
}

/* Moderation above Content, which is the order an operator's day runs in:
   what is waiting first, then the wiki it is about. The dashboard says the
   same two numbers, but this is where you act on them -- and a queue you have
   to open to discover is empty is a queue you stop opening. */
const NAV: Item[] = [
  { to: '/', icon: 'dashboard', label: 'Dashboard', group: '' },
  { to: '/requests', icon: 'requests', label: 'Delete requests', group: 'Moderation',
    tally: 'requests_pending' },
  { to: '/reports', icon: 'reports', label: 'Reports', group: 'Moderation', tally: 'reports_open' },
  { to: '/abuse', icon: 'abuse', label: 'Spam & abuse', group: 'Moderation' },
  { to: '/content', icon: 'content', label: 'All content', group: 'Content' },
  { to: '/origins', icon: 'origins', label: 'Origins', group: 'Content', tally: 'origin_flags_open' },
  { to: '/comments', icon: 'comments', label: 'Comments', group: 'Content' },
  { to: '/changes', icon: 'changes', label: 'Recent changes', group: 'Content' },
  { to: '/blocks', icon: 'blocks', label: 'Blocked clients', group: 'Security', tally: 'blocked' },
  { to: '/audit', icon: 'audit', label: 'Audit log', group: 'Security' },
  { to: '/security-events', icon: 'firewall', label: 'Security events', group: 'Security' },
  ...(Object.keys(sections) as Section[]).map(icon => ({
    to: '/ops/' + icon, icon, label: sections[icon], group: 'Operations', shortcuts: tabLinks(icon),
  })),
  { to: '/plugin', icon: 'plugin', label: 'Editor plugin', group: 'Reach' },
  { to: '/operators', icon: 'operators', label: 'Operators', group: 'Settings' },
]

/** The one key that works on every page.

    `/` is where every tool an operator already uses puts search, and here it
    is also the way in to the only full-text search the panel has -- so from a
    page without a box it goes and finds the one on the content list rather
    than doing nothing. A command palette over six routes would be a second
    navigation for a rail that fits on one screen; this is the part of one
    that earns its keep.

    Nothing destructive has a key, single or otherwise. Arrows and Enter move
    and open, Escape closes, and every decision is still a button somebody
    has to aim at. */
function Keys() {
  const go = useNavigate()
  const { pathname } = useLocation()
  const chasing = useRef(false)

  /* The focus after the trip, in an effect keyed on the route rather than in
     a frame callback after `go`. React commits when it commits; an effect on
     the new pathname is the one moment the box is guaranteed to exist. */
  useEffect(() => {
    if (!chasing.current) return
    chasing.current = false
    document.querySelector<HTMLInputElement>('input[type=search]')?.focus()
  }, [pathname])

  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return
      const hit = e.target as HTMLElement | null
      if (hit?.matches('input, select, textarea')) return
      e.preventDefault()
      const box = document.querySelector<HTMLInputElement>('input[type=search]')
      if (box) {
        box.focus()
        box.select()
      } else {
        chasing.current = true
        go('/content')
      }
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [go])
  return null
}

/** The rail.

    Sticky and full height on a desktop, lying across the top and scrolling
    sideways below 900. Not a drawer: a table needs the width more than the
    navigation does, but an operator moving between a report and the entry it is
    about should not pay a tap for it either way. */
function Rail({ who, stats, onOut }: { who: Who; stats: Stats | null; onOut: () => void }) {
  const { pathname } = useLocation()

  const [open, setOpen] = useState<string | null>(null)
  useEffect(() => {
    document.querySelector('.nav [aria-current="page"]')?.scrollIntoView({
      block: 'nearest', inline: 'nearest',
    })
  }, [pathname])

  return (
    <nav className="rail">
      <div className="rail-top">
        <Link to="/" className="rail-logo">
          Na<span>mb</span>a
        </Link>
        <span className="rail-sub">Back office</span>
      </div>
      <div className="nav">
        {NAV.map((item, i) => {
          /* The heading prints on the first item of each run. Off the previous
             entry rather than a variable carried across the map: NAV is static,
             so the neighbour is the same answer without a mutation mid-render. */
          const head = item.group && item.group !== NAV[i - 1]?.group ? item.group : ''
          const on = pathname === item.to || pathname.startsWith(item.to + '/')
          const n = item.tally && stats ? stats[item.tally] : 0
          const expanded = open === item.to
          return (
            <div className="nav-item" key={item.to}>
              {head && <div className="nav-group">{head}</div>}
              <div className={on ? 'nav-row on' : 'nav-row'}>
                <Link to={item.to} aria-current={on ? 'page' : undefined}>
                  <NavIcon name={item.icon} />
                  {item.label}
                  {!!n && <span className="tally">{n}</span>}
                </Link>
                {item.shortcuts && (
                  <button aria-label={item.label + ' shortcuts'} aria-expanded={expanded}
                    onClick={() => setOpen(expanded ? null : item.to)}>
                    <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
                      <path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.6" />
                    </svg>
                  </button>
                )}
              </div>
              {expanded && item.shortcuts?.map(([label, url]) =>
                <Link className="nav-child" key={url} to={url}>{label}</Link>)}
            </div>
          )
        })}
      </div>
      <div className="rail-foot">
        <span className="keys">
          <kbd>/</kbd> search <kbd>↑↓</kbd> move <kbd>↵</kbd> open <kbd>esc</kbd> close
        </span>
        <b>{who.email}</b>
        <span className="role">{who.role}</span>{' · '}
        {/* a link rather than a button: it is the one control down here and a
            filled capsule for "leave" in the corner of every page is louder
            than leaving deserves */}
        <a href="#out" onClick={(e) => { e.preventDefault(); onOut() }}>
          sign out
        </a>
      </div>
    </nav>
  )
}

/** The gate, and the only place the answer to "who am I" is asked for.

    Three states and they are genuinely three: still asking, nobody, somebody.
    Drawing the login screen while the answer is in flight would flash it at
    every operator on every reload, which is the one thing a login screen must
    not do. */
export default function AdminApp() {
  const [who, setWho] = useState<Who | null>(null)
  const [asked, setAsked] = useState(false)
  const [stats, setStats] = useState<Stats | null>(null)

  useEffect(() => {
    adm.me().then(setWho, () => setWho(null)).finally(() => setAsked(true))
  }, [])

  /* The rail's waiting-counts and the dashboard's are one fetch. Handed down
     rather than fetched twice: they are the same numbers and two requests would
     let them disagree on screen. */
  const refresh = useCallback(() => {
    adm.stats().then(setStats, () => setStats(null))
  }, [])

  useEffect(() => {
    if (who) refresh()
  }, [who, refresh])

  async function out() {
    try {
      await adm.logout()
    } finally {
      /* Signed out either way. A logout that failed on the wire has still
         ended this browser's session as far as the operator is concerned, and
         leaving them apparently signed in is the worse of the two lies. */
      setWho(null)
      setStats(null)
    }
  }

  if (!asked) return <div className="gate" />
  if (!who) return <Login onIn={setWho} />

  return (
    <BrowserRouter basename="/admin">
      <Keys />
      <div className="shell">
        <Rail who={who} stats={stats} onOut={out} />
        <main className="main">
          <Routes>
            <Route path="/" element={<Dashboard stats={stats} onChange={refresh} />} />
            <Route path="/content" element={<Content />} />
            {/* An entry, not a drawer: the diff wants the width, and the page
                is linkable -- an operator working a queue needs to be able to
                send one of these to somebody. */}
            <Route path="/content/:id" element={<Entry />} />
            <Route path="/requests" element={<Requests onChange={refresh} />} />
            <Route path="/reports" element={<Reports onChange={refresh} />} />
            {/* The brief's nav has "Revision History" under Content. A
                wiki-wide list of revisions is what recent changes *is* -- a
                revision history belongs to one entry, and that one is on the
                entry's page. */}
            <Route path="/changes" element={<Log kind="anon" />} />
            <Route path="/abuse" element={<Abuse />} />
            <Route path="/origins" element={<Origins onChange={refresh} />} />
            <Route path="/comments" element={<Comments onChange={refresh} />} />
            <Route path="/blocks" element={<Blocks />} />
            <Route path="/audit" element={<Log kind="admin" />} />
            <Route path="/plugin" element={<Plugin />} />
            <Route path="/operators" element={<Operators who={who} />} />
            <Route path="/security-events" element={<Operations />} />
            <Route path="/ops/:section" element={<Operations />} />
            {/* Anything else is a stale bookmark from a version of the panel
                that had more pages, or a typed path. Home, rather than a
                dead end: there is nowhere else to be in here. */}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  )
}
