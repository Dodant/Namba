import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  ABBR_BUCKETS, api, BUCKETS, entryPath, FORMATS, MONTH_BUCKETS, sectionOf,
  tagLabel, tagPath, type Format, type NumberEntry, type Post,
} from '../api'
import {
  fmtCount, fmtDate, marker, monthDay, monthName, numSize, plain, plainLines, showDay,
  showDateWithYear, showValue, todayMonthDay,
} from '../format'
import { Like } from '../components/PostCard'
import { Views } from '../components/Views'
import { useAsync } from '../useAsync'
import { useUi, type Messages } from '../uiLocale'

/* one path instead of an icon package -- it inherits currentColor and the
   row's font size, so it stays as quiet as the text beside it */
export const Photo = ({ label }: { label: string }) => (
  <svg className="ix-img" viewBox="0 0 16 16" role="img" aria-label={label}>
    <rect x="1.4" y="3" width="13.2" height="10" rx="1.6" fill="none"
          stroke="currentColor" strokeWidth="1.3" />
    <circle cx="5.4" cy="6.6" r="1.2" fill="currentColor" />
    <path d="M2.2 12.2 6 8.6l2.4 2.3 2.2-2.1 3.2 3.1" fill="none"
          stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
  </svg>
)

/* split on a single capture group: odd slots are the matches, and they keep the
   text's own casing, so "Hepta" stays "Hepta" */
function mark(text: string, rx: RegExp) {
  return text
    .split(rx)
    .map((part, i) =>
      i % 2 ? (
        <b className="hit" key={i}>
          {part}
        </b>
      ) : (
        <Fragment key={i}>{part}</Fragment>
      ),
    )
}

/* Two ways to read the same wiki: down the numbers, or along the dates. They
   share nothing but the header, so they are two components rather than one
   with a branch in the middle of its hooks. */
export default function Home({ lang }: { lang: string }) {
  const [params] = useSearchParams()
  return params.get('view') === 'feed' ? <Feed lang={lang} /> : <Index lang={lang} />
}

function Feed({ lang }: { lang: string }) {
  const { locale, m } = useUi()
  const [offset, setOffset] = useState(0)
  const [shown, setShown] = useState<Post[]>([])
  const [lastPageSize, setLastPageSize] = useState(0)
  /* sort=recent is updated_at DESC, so an entry someone rewrote this morning
     comes back to the top. Sorted by the API, not here: a client-side sort
     over a bounded page is only right until the twenty-first entry. */
  const posts = useAsync(
    () => api.posts({ sort: 'recent', limit: FEED_PAGE_SIZE, offset, lang }),
    [lang, offset],
  )

  /* A click on "More" must add to what the reader was already scanning, not
     swap twenty familiar cards for twenty new ones. The id check also makes a
     quick double click harmless if a recently edited item moves between the
     two requests. */
  useEffect(() => {
    const page = posts.data
    if (!page) return
    setLastPageSize(page.length)
    setShown((before) =>
      offset === 0
        ? page
        : [...before, ...page.filter((p) => !before.some((old) => old.id === p.id))],
    )
  }, [posts.data, offset])

  /* Translation preference changes the copy in every card, so the old
     language must not remain above the first page of the new one. */
  useEffect(() => {
    setOffset(0)
    setShown([])
    setLastPageSize(0)
  }, [lang])

  return (
    <>
      <p className="feed-intro">
        {m.home.feedIntro}
      </p>

      {posts.err && (
        <p className="err" role="alert">
          {posts.err}
        </p>
      )}
      {posts.loading && !posts.data && (
        <p className="empty" role="status">
          {m.common.loading}
        </p>
      )}

      {shown.map((p: Post) => (
        <article className="fx" key={p.id}>
          <Link
            className={`fx-num ${numSize(showValue(p.value, p.grouped, locale, p.format))}`}
            to={entryPath(p.value, p.format)}
          >
            {showValue(p.value, p.grouped, locale, p.format)}
          </Link>
          <h2>
            <Link to={`/p/${p.id}`}>{p.title}</Link>
          </h2>
          <div className="fx-body">
            {p.body && <p>{plain(p.body)}</p>}
            <div className="meta">
              {p.tags.map((t) => (
                <Link key={t} className="tag" to={tagPath(t)}>
                  {tagLabel(t)}
                </Link>
              ))}
              <span>
                {m.common.by(p.author)}{' '}<span className="when">· {fmtDate(p.created_at, locale)}</span>
              </span>
              {p.updated_at !== p.created_at && (
                <span>
                  · {m.common.edited(fmtDate(p.updated_at, locale), p.edited_by)}
                </span>
              )}
              <Views count={p.views} />
              <span className="likes">
                {p.in_memoriam ? '🕯' : '♥'} {fmtCount(p.likes, locale)}
              </span>
            </div>
          </div>
        </article>
      ))}

      {!posts.loading && !shown.length && (
        <p className="empty">
          {m.home.empty} <Link to="/new">{m.common.addFirst}</Link>
        </p>
      )}
      {!!shown.length && lastPageSize === FEED_PAGE_SIZE && (
        <div className="feed-more">
          <button
            type="button"
            className="btn outline"
            disabled={posts.loading}
            onClick={() => setOffset((n) => n + FEED_PAGE_SIZE)}
          >
            {posts.loading ? m.common.loading : m.home.moreRecent}
          </button>
        </div>
      )}
    </>
  )
}

const FEED_PAGE_SIZE = 20

/* Past this many entries one number is a wall in the middle of an index you
   are reading down, so the first ten are drawn and the rest wait behind a
   "more" under them. Ten because that is about a screen of rows on a phone:
   a number with nine meanings is a row you scroll past, not one you have to
   get around. */
const FOLD_OVER = 10

/* Which rows had to be cut. An index is read down the numerals, so a row is
   one line and what does not fit is clipped -- but whether a given line was
   clipped is a measurement, and CSS cannot ask it, so the class goes on from
   here and `.ix-more` is drawn off it.

   Queried off the document rather than a ref, because `Index` is the only
   thing in the app that renders an `.ix-link` and the fragment it returns has
   no element to hang one on -- and at module scope rather than inside the
   effect that calls it, because it closes over nothing and the In Memoriam
   fold has to be able to call it too.

   Three things move a row's width or reveal one: a window resize, the fonts
   arriving after the first paint with `display=swap` wider than what they
   replace, and the In Memoriam fold opening. That third one is about a
   browser this app cannot ask about. A closed <details> hides its content with
   `content-visibility` where `::details-content` is implemented, which keeps
   the rows laid out and measurable while they are hidden, and with
   `display: none` where it is not -- and measured at `display: none` a row is
   0 wide, is never marked, and no later pass corrects it, because every other
   band in this index is open when it is first drawn and nothing else here ever
   reveals a row. So the fold measures again on open. One layout on a gesture
   the reader made, and the row is right either way. */
function measure() {
  const links = [...document.querySelectorAll<HTMLElement>('.ix-link')]
  /* Clear first, and that is the whole of this. `See more` costs the line
     about 60px, so measuring while it is on screen asks "does this fit in the
     space left after the button", which a cut row can only ever answer yes to
     -- the control makes the case for its own existence and no row ever gives
     it back: not a widened window, and not the fonts pass, since a row marked
     while the fallback font is showing stays marked once Newsreader arrives
     narrower. So every pass starts from a row with nothing at the end of it
     and asks the question that was meant: is anything hidden at all. */
  links.forEach((el) => el.classList.remove('cut'))
  // read all, then write all -- interleaving them is a layout per row
  const over = links.map((el) => el.scrollWidth > el.clientWidth + 1)
  links.forEach((el, i) => el.classList.toggle('cut', over[i]))
}

/* The Integer bands in the rail, where "1,000 – 9,999" does not fit: the
   lower bound of each, as a power of ten -- 10⁰ and 10¹ too, so the rail is
   one scale with the heatmap's row labels. Digits and superscripts read the
   same in every locale, and the link carries the band's own label as its
   accessible name. */
const INT_SHORT: Record<(typeof BUCKETS)[number], string> =
  { '1': '10⁰', '10': '10¹', '100': '10²', '1000': '10³', '10000+': '10⁴+' }

/* One band of the index. `keep`, `now` and `sub` are the Calendar tab's alone:
   every other band is drawn only when it has rows, no other index has a band
   the date makes current, and no other index splits one. */
type Band = {
  /* the bucket key, which is the band's fragment: `#band-K`, `#band-1000`,
     `#band-11`. Locale-neutral, so a link someone sends survives a reader in
     another language. */
  id: string
  label: string
  /* what the index's rail calls it where the label is too wide for it */
  short?: string
  items: NumberEntry[]
  subs?: { label: string; items: NumberEntry[] }[]
  keep?: boolean
  now?: boolean
}

/* A month's three lists: what the day means, what happened on it, and who died
   on it. The split is per *entry* and not per date, so December 25 can appear
   in every list without moving the whole date because of one entry. */
function sideOf(rows: NumberEntry[], want: 'ordinary' | 'on-this-day' | 'memorial') {
  return rows
    .map((row) => ({
      ...row,
      entries: row.entries.filter((e) => want === 'memorial'
        ? e.in_memoriam
        : want === 'on-this-day'
          ? e.on_this_day
          : !e.in_memoriam && !e.on_this_day),
    }))
    .filter((row) => row.entries.length > 0)
}

/* A dated line carries a year, but its place in the month does not come from
   that year or from who or what it is about. It is a calendar list, read from
   the first day of the month to the last. */
function byCalendarDay(a: NumberEntry, b: NumberEntry) {
  return (monthDay(a.value)?.[1] ?? Number.MAX_SAFE_INTEGER)
    - (monthDay(b.value)?.[1] ?? Number.MAX_SAFE_INTEGER)
}

/* A band's two figures, folds included: the numbers in it and the entries
   under them. Dates are counted by `value` because a split one is in more
   than one list and is still one date. The band head says both in words; the
   rail says them as `4 - 6`. */
function bandFigures(band: Band) {
  const all = [...band.items, ...(band.subs ?? []).flatMap((sub) => sub.items)]
  return {
    subjects: band.subs ? new Set(all.map((row) => row.value)).size : all.length,
    entries: all.reduce((n, row) => n + row.entries.length, 0),
  }
}

/* "8 numbers · 21 entries". The row count on its own says how far the band
   scrolls and nothing about how much is in it -- eight numbers is eight
   entries on a thin band and forty on a busy one, and the second figure is
   the one that moves as the wiki fills up. Both, because the band folds:
   closed, this line is all it says about itself. The first noun follows the
   section: the Abbreviation band counts abbreviations and the Calendar band
   counts dates, not numbers. */
function bandCount(band: Band, format: Format, m: Messages) {
  const { subjects, entries } = bandFigures(band)
  return m.home.bandCount(
    subjects,
    m.common.subject(sectionOf(format), subjects),
    entries,
  )
}

/* The strip every index wears, Origins included: the six formats and, past
   the last divider, the one tab that is not a format. With no `format` the
   Origins tab is the page you are on. `query` is what a format tab carries
   across -- the category filter, which Origins has none of. */
export function FmtTabs(
  { format, query = {} }: { format?: Format; query?: Record<string, string> },
) {
  const { m } = useUi()
  /* The strip keeps whole words and scrolls, so the tab you are on can start
     off the end of it -- and a strip showing four tabs with no underline on
     any of them says the page belongs to none of them. Nothing in CSS can ask
     "which one is current"; this is the smallest thing that can.

     `inline: 'nearest'` moves it the least that will do, so a tab already on
     screen -- which is every tab you reach by tapping one -- does not slide.
     `block: 'nearest'` is what keeps it off the vertical scroll: without it
     this fights ScrollTop in App for where the page starts. A layout effect
     rather than an effect, or the first paint is at scrollLeft 0 and the
     strip visibly jumps. */
  const strip = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    strip.current
      ?.querySelector('[aria-current="page"]')
      ?.scrollIntoView({ inline: 'nearest', block: 'nearest' })
  }, [format])

  return (
    <nav className="tabs fmts" ref={strip} aria-label={m.home.entryKinds}>
      {FORMATS.map((f, i) => (
        <Link
          key={f}
          /* .apart wherever the section changes, not on a position in
             FORMATS: the gaps are the /n/, /c/ and /a/ lines, so reordering
             that array moves the tabs and leaves the gaps where they
             belong. index.css draws each one as 12px and a hairline -- the
             strip scrolls rather than spreading, so there is no free space
             to spend -- and two of them make three groups read as three. */
          className={`${i > 0 && sectionOf(f) !== sectionOf(FORMATS[i - 1])
            ? 'apart ' : ''}${f === format ? 'on' : ''}`}
          aria-current={f === format ? 'page' : undefined}
          to={`/?${new URLSearchParams({
            format: f,
            ...query,
          })}`}
        >
          {/* Whole words at every width. Six of them want past 400px and a
              320px screen has 288, so the strip scrolls -- see .tabs.fmts
              in index.css, and the layout effect above, which is what keeps
              the tab you are on from starting off the end of it. A label
              here is its label: the strip scrolls rather than shortening
              them to "Int" and "Abbr." to fit. */}
          {m.format[f]}
        </Link>
      ))}
      {/* Not a format: links between names, on a page of its own. Apart
          for the reason the other two gaps are -- the section changes. */}
      <Link
        className={`apart ${format ? '' : 'on'}`}
        aria-current={format ? undefined : 'page'}
        to="/origins"
      >
        {m.origins.title}
      </Link>
    </nav>
  )
}

function Index({ lang }: { lang: string }) {
  const { locale, m } = useUi()
  const [params, setParams] = useSearchParams()
  // an unknown ?format= is the first tab, not a request the API refuses
  const format: Format = FORMATS.find((f) => f === params.get('format')) ?? 'INTEGER'
  const tag = params.get('tag') ?? ''
  /* its own param rather than a reserved tag: tags are free-form, so any word
     meaning "none" is a word somebody can coin. One filter at a time. */
  const untagged = !tag && params.has('untagged')

  const tags = useAsync(() => api.tags({ format }), [format])
  const numbers = useAsync(() => api.numbers({ format, tag, lang, untagged: untagged ? '1' : undefined }),
    [format, tag, lang, untagged],
    true,
  )

  /* Which rows had to be cut -- see `measure` above. A window resize and the
     fonts arriving are the two passes it needs; the In Memoriam fold adds
     a third of its own, on the element that opens it. */
  useEffect(() => {
    measure()
    document.fonts.ready.then(measure)
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [numbers.data])

  /* Where the reader is, for the rail: the first band still crossing the
     window below the sticky header. One observer over every band, and the
     answer is an id rather than an index so it means the same thing after the
     rows reload under it. */
  const [here, setHere] = useState('')
  useEffect(() => {
    const els = [...document.querySelectorAll<HTMLElement>('.ix-bands .band')]
    const seen = new Map<string, boolean>()
    const io = new IntersectionObserver((list) => {
      list.forEach((e) => seen.set(e.target.id, e.isIntersecting))
      setHere(els.find((el) => seen.get(el.id))?.id ?? '')
    /* the line is under the sticky header above 900 and near the top of the
       window below it, where nothing sticks */
    }, { rootMargin: `${matchMedia('(min-width: 901px)').matches ? -110 : -20}px 0px -60% 0px` })
    els.forEach((el) => io.observe(el))
    return () => io.disconnect()
  }, [numbers.data])

  /* The rail's bar sits on the current line; index.css slides it there. */
  useLayoutEffect(() => {
    const nav = document.getElementById('ix-toc')
    if (!nav) return
    const a = nav.querySelector<HTMLElement>('a[aria-current]')
    if (a) {
      nav.style.setProperty('--at', `${a.offsetTop}px`)
      nav.style.setProperty('--h', `${a.offsetHeight}px`)
    }
    // an attribute, not a class: React owns className and rewrites it
    nav.toggleAttribute('data-placed', !!a)
  }, [here, numbers.data])

  /* A band link opened cold -- sent, bookmarked, a new tab -- reaches
     ScrollTop's hash effect before the first answer has drawn the band, and
     the hash does not change again to send it back. So the first answer goes
     there itself, once: later answers are a filter or a language changing
     under a reader who has moved on. */
  const arrived = useRef(false)
  useLayoutEffect(() => {
    if (arrived.current || !numbers.data) return
    arrived.current = true
    const el = location.hash.startsWith('#band-') && document.getElementById(location.hash.slice(1))
    if (!(el instanceof HTMLDetailsElement)) return
    el.open = true
    el.scrollIntoView()
    // the fonts can land after it and push it off, as in ScrollTop
    const y = scrollY
    document.fonts.ready.then(() => { if (scrollY === y) el.scrollIntoView() })
  }, [numbers.data])

  /* A popover left open while the window widens past 560 stays in the top
     layer with none of its phone geometry; the rail is back in its column. */
  useEffect(() => {
    const wide = matchMedia('(min-width: 561px)')
    const close = () => {
      const nav = document.getElementById('ix-toc')
      if (wide.matches && nav?.matches(':popover-open')) nav.hidePopover()
    }
    wide.addEventListener('change', close)
    return () => wide.removeEventListener('change', close)
  }, [])

  function setFilter(value: string, bare = false) {
    const next = new URLSearchParams(params)
    next.delete('tag')
    next.delete('untagged')
    if (value) next.set('tag', value)
    if (bare) next.set('untagged', '1')
    setParams(next)
  }

  /* off the rows, not off the URL: while the next format loads, the rows on
     screen are still the last one's, and "Decimal" over a list of integers is
     a worse answer than a heading that lags a frame behind the tab. */
  const shownFormat = numbers.data?.[0]?.format ?? format
  const rows = numbers.data ?? []
  const bands: Band[] =
    shownFormat === 'INTEGER'
      ? BUCKETS.map((b) => ({
          id: b,
          label: m.buckets[b],
          short: INT_SHORT[b],
          items: rows.filter((n) => n.bucket === b),
        }))
      : shownFormat === 'ABBR'
        ? ABBR_BUCKETS.map((b) => ({
            id: b,
            /* a letter is its own label in every locale; the two ranges
               space their dash the way the integer bands do */
            label: b.replace('-', ' – '),
            items: rows.filter((n) => n.bucket === b),
          }))
        : shownFormat === 'CALENDAR'
          ? MONTH_BUCKETS.map((b) => ({
              id: b,
              /* Intl knows the month names in all seven locales, so there is
                 no thirteenth row to keep in `m.buckets` -- and no 84 of them
                 once every locale answers */
              label: monthName(Number(b), locale),
              items: sideOf(rows.filter((n) => n.bucket === b), 'ordinary'),
              subs: [
                {
                  label: m.home.onThisDay,
                  items: sideOf(rows.filter((n) => n.bucket === b), 'on-this-day')
                    .sort(byCalendarDay),
                },
                {
                  label: m.home.inMemoriam,
                  items: sideOf(rows.filter((n) => n.bucket === b), 'memorial')
                    .sort(byCalendarDay),
                },
              ],
              /* the one index that draws a band with nothing in it:
                 twelve months are a calendar, and a year missing August reads
                 as a bug rather than as a month nobody has written about. */
              keep: true,
              /* the month it is, in blue. Every month is open, so what the
                 reader needs is not a month to open but where in twelve to
                 look. Read at render rather than held: a page left open
                 overnight is on the right month the next time it draws.
                 Local time, because the reader's calendar is the reader's. */
              now: b === todayMonthDay().slice(0, 2),
            }))
          : [{ id: shownFormat, label: m.format[shownFormat], items: rows }]
  const drawn = (band: Band) => band.items.length > 0 || !!band.keep
  /* Integer, Abbreviation and Calendar band their list; the other three are
     one band, and a table of contents with one line in it is a heading. */
  const toc = bands.length > 1 && bands.some(drawn)

  return (
    <>
      <FmtTabs format={format} query={tag ? { tag } : untagged ? { untagged: '1' } : {}} />

      {/* Wears .band so it folds and reads like the bands under it. Closed by
          default -- twenty chips is a wall in front of the thing people came
          for, and the summary carries the filter so a folded panel never
          hides which one is on. */}
      <details className="band chips-fold">
        <summary className="band-head">
          <h2>{m.home.categories}</h2>
          {/* outside the h2: heading type is uppercase here, and a tag that
              reads BOOK beside a chip reading book is the same word twice */}
          {tag && <span className="active">{tagLabel(tag)}</span>}
          {untagged && <span className="active">{m.home.untagged}</span>}
          <span className="rule" />
          <span className="n">
            {m.common.tags(tags.data?.length ?? 0)}
          </span>
        </summary>
        <div className="chips">
          <button
            className={`chip ${tag || untagged ? '' : 'on'}`}
            aria-pressed={!tag && !untagged}
            onClick={() => setFilter('')}
          >
            {m.home.all}
          </button>
          {/* no count: /api/tags counts tags, and this is the absence of one */}
          <button
            className={`chip ${untagged ? 'on' : ''}`}
            aria-pressed={untagged}
            onClick={() => setFilter('', !untagged)}
          >
            {m.home.untagged}
          </button>
          {(tags.data ?? []).map((t) => (
            <button
              key={t.tag}
              className={`chip ${t.tag === tag ? 'on' : ''}`}
              aria-pressed={t.tag === tag}
              onClick={() => setFilter(t.tag === tag ? '' : t.tag)}
            >
              {tagLabel(t.tag)}
              <span className="n">{fmtCount(t.count, locale)}</span>
            </button>
          ))}
        </div>
      </details>

      {numbers.err && (
        <p className="err" role="alert">
          {numbers.err}
        </p>
      )}
      {/* only the first load says so: a reload keeps the list it has, and a
          line that replaced it would be the collapse all over again */}
      {numbers.loading && !numbers.data && (
        <p className="empty" role="status">
          {m.common.loading}
        </p>
      )}

      {/* The rail is first in the source, so it is the first thing a keyboard
          or a screen reader meets, and index.css moves it to the right. Every
          band is listed, the empty ones as a span nobody can press: the rail
          keeps one shape per tab, so a reader's eye learns where K is. A
          press is a plain fragment link; ScrollTop's hash effect opens a
          closed band and scroll-padding-top keeps it clear of the header. */}
      <div className={toc ? 'ix-bands rail' : 'ix-bands'}>
        {toc && (
          <nav
            id="ix-toc"
            className={`ix-toc${shownFormat === 'CALENDAR' ? ' words' : ''}`}
            aria-label={m.home.jumpTo}
            /* A rail on a wide screen and a popover on a narrow one: the same
               element, with index.css overriding the UA's hiding above 560.
               A press inside does not light-dismiss, so a jump closes it. */
            popover="auto"
            onClick={(e) => {
              const nav = e.currentTarget
              const a = (e.target as Element).closest('a')
              if (!a) return
              /* the band you are on was closed by hand: the hash does not
                 change, so ScrollTop is not asked, and the link opens it */
              const band = document.getElementById(a.hash.slice(1))
              if (band instanceof HTMLDetailsElement) band.open = true
              if (nav.matches(':popover-open')) nav.hidePopover()
            }}
          >
            {bands.map((band) => drawn(band)
              ? (
                <a
                  key={band.id}
                  href={`#band-${band.id}`}
                  className={band.now ? 'now' : undefined}
                  aria-current={here === `band-${band.id}` ? 'location' : undefined}
                  /* the band's own label, not `10³`, and the count said in
                     words rather than as a bare figure after it */
                  aria-label={`${band.label} · ${bandCount(band, shownFormat, m)}`}
                >
                  {band.short ?? band.label}
                  <span className="n">
                    {fmtCount(bandFigures(band).subjects, locale)} - {fmtCount(bandFigures(band).entries, locale)}
                  </span>
                </a>
              )
              : <span key={band.id} aria-hidden="true">{band.short ?? band.label}</span>)}
          </nav>
        )}
        {/* the way in on a phone, beside ToTop; it says where you are, so the
            rail's aria-current is on screen without opening it */}
        {toc && (
          <button type="button" className="btn ix-jump" popoverTarget="ix-toc">
            {m.home.jumpTo}
            {here && ' '}
            {here && <b>{bands.find((b) => `band-${b.id}` === here)?.short
              ?? bands.find((b) => `band-${b.id}` === here)?.label}</b>}
          </button>
        )}
        <div>
          {bands.map(
            (band) =>
              drawn(band) && (
                /* <details>, not a button and a piece of state: the browser
                   already knows how to open and close a disclosure, and it
                   gets the keyboard and the screen reader right for free.
                   Open, every one of them, the Calendar's twelve months
                   included -- the index is the page, and closed headings are a
                   table of contents, not a wiki. */
                <details className="band" id={`band-${band.id}`} key={band.id} open>
                  <summary className="band-head">
                    <h2 className={band.now ? 'now' : undefined}>{band.label}</h2>
                    <span className="rule" />
                    <span className="n">
                      {bandCount(band, shownFormat, m)}
                    </span>
                  </summary>
                  <ol className="index">
                    {band.items.map((row) => (
                      <IndexRow key={`${row.format}-${row.value}`} row={row} />
                    ))}
                  </ol>
                  {/* Dates connected to people who have died, at the foot of the month and
                      closed. The same disclosure a number past FOLD_OVER gets --
                      `.ix-fold`, one level in and one step quieter than the band
                      head above it -- because it is the same gesture at the same
                      scale. Closed is the point: a month is read for what its days
                      mean, and this is the list you go looking for.

                      onToggle is not decoration: these are the only rows in the
                      index that are hidden when they are first drawn, and whether
                      a hidden row can be measured is the browser's call. See
                      `measure` above. */}
                  {band.subs?.map((sub) => sub.items.length > 0 && (
                    <details className="band-sub" onToggle={measure} key={sub.label}>
                      <summary className="ix-fold">
                        {/* `common.entries` and not `home.moreEntries`: that one
                            counts what a row's own fold holds back, not what a
                            list holds. */}
                        <span>
                          {sub.label} · {m.common.entries(
                            sub.items.reduce((n, row) => n + row.entries.length, 0),
                          )}
                        </span>
                      </summary>
                      <ol className="index">
                        {sub.items.map((row) => (
                          <IndexRow key={`${row.format}-${row.value}`} row={row} dated />
                        ))}
                      </ol>
                    </details>
                  ))}
                </details>
              ),
          )}
        </div>
      </div>

      {!numbers.loading && !numbers.data?.length && (
        <p className="empty">
          {m.notFound} <Link to="/new">{m.common.addFirst}</Link>
        </p>
      )}
    </>
  )
}


/** One entry filed under a number: the line, the layer behind it, and its response.

    Its own component because a row is three things at once -- a line clipped
    to one line, a popover that lays the same entry out with the room a layer
    has, and the button that opens the second from the first -- and written
    inline it puts a hundred lines and three more levels of nesting between a
    band and the numerals it bands. */
function IndexEntry(
  { entry, shownValue, dateWithYear, sameDate, mark }:
  {
    entry: NumberEntry['entries'][number]
    /** the number as the row above it draws it: the layer leads with it, the
        way every hero in this app does, which is the shape a row cannot take */
    shownValue: string
    /** The date and year as one localized phrase, in either dated fold. */
    dateWithYear?: string
    /** the line above already says this date, so this one leaves it blank */
    sameDate?: boolean
    /** lights up this number in a title or a blurb, written and spelled */
    mark: (text: string) => ReactNode
  },
) {
  const { m } = useUi()
  return (
    // the response sits outside the link: a button inside an anchor is invalid,
    // and both want the same click
    <div className="ix-e">
      <Link className="ix-link" to={`/p/${entry.id}`}>
        {/* Inside the link and leading the line: ordinary rows show the year,
            while a dated row combines the localized date and year into one
            phrase. The row stays one click and one ellipsis; putting either
            outside it would add a second flex item for clipping to manage. */}
        {dateWithYear
          ? <span className={sameDate ? 'yr same' : 'yr'}>{dateWithYear}</span>
          : entry.year != null && <span className="yr">{entry.year}</span>}
        <span className="ix-t">{mark(entry.title)}</span>
        {entry.image && <Photo label={m.home.hasImage} />}
        {entry.body && <span className="ix-b"> — {mark(plain(entry.body.split(/\r\n|\r|\n/, 1)[0]))}</span>}
      </Link>
      {/* The way through when the line was cut, and it opens the line rather
          than going anywhere -- the title next to it is already the link to
          the entry, so a second one here was the same click twice.

          popovertarget and [popover], so the browser owns the layer: the top
          layer, light dismiss on a click outside, Escape, and one open at a
          time, none of it written here. Same argument as the <details> above.
          index.css shows the button only on a .ix-link the effect marked, so a
          row that fits carries no control at all -- not on screen and not in
          the a11y tree, since display: none takes it out of both. */}
      <button className="ix-more" popoverTarget={`ix-pop-${entry.id}`}>
        {m.home.seeMore}
      </button>
      {/* The row again, laid out with the room a layer has and the row does
          not: the number it is filed under over the title, and then the blurb
          as a paragraph rather than the tail of a sentence the title started.
          Which is the whole reason it is worth opening -- the line it replaces
          reads those three things as one run-on that did not fit. */}
      <div className="ix-pop" id={`ix-pop-${entry.id}`} popover="auto">
        <p className="ix-pop-num">{shownValue}</p>
        <p className="ix-pop-title">{mark(entry.title)}</p>
        {entry.body && <p className="ix-pop-body">{mark(plainLines(entry.body))}</p>}
      </div>
      <span className="ix-like">
        <Like post={entry} />
      </span>
    </div>
  )
}

/** One number, and every meaning filed under it. */
function IndexRow({ row, dated = false }: { row: NumberEntry; dated?: boolean }) {
  const { locale, m } = useUi()
  const rx = marker(row, locale)
  const shownValue = showValue(row.value, row.grouped, locale, row.format)
  /* The month is the band heading over this row, so the column says the day
     and nothing else. "September 11" down every row of September is the
     heading repeated nine characters at a time, in the one column the index
     is read down -- and that column is 104px of tabular numerals on purpose.
     The popover below keeps the whole date: a layer has room a row does not,
     and out there the heading is behind it rather than above it. */
  const shownNum = row.format === 'CALENDAR' ? showDay(row.value) : shownValue
  /* and the day itself, the same blue as the month heading over it */
  const today = row.format === 'CALENDAR' && row.value === todayMonthDay()
  /* One day's dated entries read oldest first, which is also what puts two
     from the same year next to each other for `sameDate` to join. */
  const listed = dated
    ? [...row.entries].sort((a, b) =>
        (a.year ?? Number.MAX_SAFE_INTEGER) - (b.year ?? Number.MAX_SAFE_INTEGER))
    : row.entries
  const entries = listed.map((entry, i) => {
    const dateWithYear = dated
      ? showDateWithYear(row.value, entry.year, locale)
      : undefined
    return (
      <IndexEntry
        key={entry.id}
        entry={entry}
        shownValue={dateWithYear ?? shownValue}
        dateWithYear={dateWithYear}
        /* the first row under "more" says its date again: the line above it
           there is the summary, not the entry it would be leaning on */
        sameDate={dated && i > 0 && i !== FOLD_OVER
          && listed[i - 1].year === entry.year}
        mark={(text) => mark(text, rx)}
      />
    )
  })

  return (
    <li className={`ix${dated ? ' dated' : ''}`}>
      {!dated && <Link
        className={`ix-num ${numSize(shownNum)}${today ? ' now' : ''}`}
        to={entryPath(row.value, row.format)}
        /* the colour is the whole of it on screen; this is the half of it a
           screen reader gets */
        aria-current={today ? 'date' : undefined}
        /* only where the column is showing a shortened form: a link whose
           whole accessible name is "11" has lost what the heading above it
           was carrying, and nothing reads a heading for a link it jumps to */
        aria-label={shownNum === shownValue ? undefined : shownValue}
      >
        {shownNum}
      </Link>}
      <div className="ix-titles">
        {entries.slice(0, FOLD_OVER)}
        {/* <details> and not a piece of state, the same as the band above it:
            the browser owns the collapse and gets the keyboard and the screen
            reader right for free. Closed, and under the first ten, so the
            rest is one click past the rows already read. The rows need a box
            of their own in here: a <details> puts everything after the
            summary into one anonymous content box, and the column's gap
            would fall around that box rather than between the rows in it.
            Measured on open, like the In Memoriam fold -- see `measure`. */}
        {entries.length > FOLD_OVER && (
          <details onToggle={measure}>
            <summary className="ix-fold">
              {m.home.moreEntries(entries.length - FOLD_OVER)}
            </summary>
            <div className="ix-list">{entries.slice(FOLD_OVER)}</div>
          </details>
        )}
      </div>
    </li>
  )
}
