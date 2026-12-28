import { useCallback, useEffect, useState } from 'react'
import { errorText, POST_STATUSES } from '../../api'
import { adm, type OriginFlag, type OriginRow, type Page, type Remark } from '../api'
import { Remarks } from '../sheet'
import { useAction, useUrlFilters } from '../state'
import { Badge, Confirm, Drawer, Empty, Fail, Head, Loading, NoteField, Pager, Table, When } from '../ui'

const PER = 50

const COLS = ['Name', 'Came from', 'Story', 'By', 'When', 'Status', 'Comments', 'Flags', '']

/** What was said beside one link. Mounted per link, so an answer that lands
    after the drawer closed is nobody's. */
function Talk({ id }: { id: number }) {
  const [rows, setRows] = useState<Remark[] | null>(null)
  const [err, setErr] = useState('')
  const load = useCallback(() => {
    setErr('')
    adm.originComments(id).then(setRows, (e) => setErr(errorText(e)))
  }, [id])
  useEffect(load, [load])
  return (
    <>
      <Fail msg={err} onRetry={load} />
      {rows ? <Remarks rows={rows} origin onDone={load} /> : !err && <Empty>Loading…</Empty>}
    </>
  )
}

/** Every link on the Origins tab, hidden ones included.

    One row is one link, never a chain: a chain is only links that happen to
    meet, so hiding one cuts the chain there and takes nothing else with it.
    The story is shown whole and as typed, for the reason an entry's body is
    shown as source -- judging one is reading what a stranger wrote. */
export default function Origins({ onChange }: { onChange: () => void }) {
  const { get, set, offset } = useUrlFilters()
  const q = get('q')
  const status = get('status', 'ALL')
  const [box, setBox] = useState(q)
  const [got, setGot] = useState<Page<OriginRow> | null>(null)
  const [err, setErr] = useState('')
  const [said, setSaid] = useState('')
  const [busy, run] = useAction(setSaid)
  const [ask, setAsk] = useState<OriginRow | null>(null)
  const [note, setNote] = useState('')
  // the link being renamed, and the two names as typed so far
  const [naming, setNaming] = useState<OriginRow | null>(null)
  const [names, setNames] = useState({ name: '', origin: '' })
  // the link whose flags are open in the dialog, and the flags once they arrive
  const [flagged, setFlagged] = useState<OriginRow | null>(null)
  const [flags, setFlags] = useState<OriginFlag[]>([])
  const [talk, setTalk] = useState<OriginRow | null>(null)

  function readFlags(o: OriginRow) {
    setSaid('')
    setFlags([])
    setFlagged(o)
    adm.originFlags(o.id).then(setFlags, (e) => setSaid(errorText(e)))
  }

  function closeFlags() {
    if (!flagged) return
    run(async () => {
      await adm.closeOriginFlags(flagged.id, note)
      setFlagged(null)
      setNote('')
      load()
      onChange()
    })
  }

  function rename() {
    if (!naming) return
    run(async () => {
      await adm.renameOrigin(naming.id, names.name, names.origin, note)
      setNaming(null)
      setNote('')
      load()
    })
  }

  function load() {
    setErr('')
    adm.origins({ q, status, limit: PER, offset })
      .then(setGot, (e) => setErr(errorText(e)))
  }

  useEffect(load, [q, status, offset])

  const hiding = ask?.status === 'ACTIVE'

  function decide() {
    if (!ask) return
    run(async () => {
      await adm.setOriginStatus(ask.id, hiding ? 'HIDDEN' : 'ACTIVE', note)
      setAsk(null)
      setNote('')
      load()
    })
  }

  return (
    <div className="page">
      <Head
        title="Origins"
        tally={got && `${got.total} links`}
        hint="One row is one link between two names. Hiding one takes it off
              the wiki and cuts any chain at that point; nothing is removed, and
              putting it back is this same button. A link readers have reported
              or asked to have removed is listed first."
      />

      <div className="bar">
        <form
          className="field grow"
          onSubmit={(e) => {
            e.preventDefault()
            set({ q: box.trim() })
          }}
        >
          <label htmlFor="og-q">Search</label>
          <input
            id="og-q"
            type="search"
            value={box}
            placeholder="A name, where it came from, anything in a story…"
            onChange={(e) => setBox(e.target.value)}
          />
        </form>
        <div className="field">
          <label htmlFor="og-status">Status</label>
          <select id="og-status" value={status} onChange={(e) => set({ status: e.target.value })}>
            <option value="ALL">All</option>
            {POST_STATUSES.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>
      </div>

      <Fail msg={err} onRetry={load} />

      {!got ? (
        !err && <Loading cols={COLS} rows={5} />
      ) : got.rows.length ? (
        <>
          <Table cols={COLS}>
            {got.rows.map((o) => (
              <tr key={o.id} className={o.status === 'ACTIVE' ? '' : 'dim'}>
                <td>
                  <b className="nw">{o.name}</b>
                  {o.name_note && <><br /><span className="hash">{o.name_note}</span></>}
                </td>
                <td>
                  <span className="nw">{o.origin}</span>
                  {o.origin_note && <><br /><span className="hash">{o.origin_note}</span></>}
                </td>
                <td className="wide">{o.body}</td>
                <td className="tight">
                  {o.author}
                  {o.lang && <span className="hash"> · {o.lang}</span>}
                </td>
                <td className="tight"><When at={o.created_at} /></td>
                <td className="tight"><Badge>{o.status}</Badge></td>
                <td className="tight">
                  {o.comments > 0 && (
                    <button className="btn small" onClick={() => setTalk(o)}
                            aria-label={`Read ${o.comments} comments on ${o.name}`}>
                      {o.comments}
                    </button>
                  )}
                </td>
                <td className="tight">
                  {o.flags > 0 && (
                    <button className="btn small" onClick={() => readFlags(o)}>{o.flags} open</button>
                  )}
                </td>
                <td className="acts">
                  {/* the wiki's own form, as an entry's edit is; it reads the
                      public list, so a hidden link has no page there */}
                  {o.status === 'ACTIVE' && (
                    <a className="btn small" href={`/origins/${o.id}/edit`} target="_blank" rel="noreferrer">
                      Edit ↗
                    </a>
                  )}
                  <button
                    className="btn small"
                    onClick={() => {
                      setSaid('')
                      setNames({ name: o.name, origin: o.origin })
                      setNaming(o)
                    }}
                  >
                    Rename
                  </button>
                  <button
                    className="btn small"
                    onClick={() => {
                      setSaid('')
                      setAsk(o)
                    }}
                  >
                    {o.status === 'ACTIVE' ? 'Hide' : 'Put back'}
                  </button>
                </td>
              </tr>
            ))}
          </Table>
          <Pager total={got.total} limit={PER} offset={offset}
                 onGo={(n) => set({ offset: String(n) })} />
        </>
      ) : (
        <Empty>{q || status !== 'ALL' ? 'Nothing matches.' : 'Nobody has filed an origin yet.'}</Empty>
      )}

      <Drawer
        open={!!talk}
        title={talk ? `${talk.name} ← ${talk.origin}` : ''}
        onClose={() => setTalk(null)}
      >
        {talk && <Talk key={talk.id} id={talk.id} />}
      </Drawer>

      <Confirm
        open={!!ask}
        title={hiding ? 'Hide this link?' : 'Put this link back?'}
        verb={hiding ? 'Hide it' : 'Put it back'}
        danger={hiding}
        busy={busy}
        onCancel={() => { setAsk(null); setNote('') }}
        onOk={decide}
      >
        <p>
          {hiding
            ? 'It leaves the Origins tab and any chain it was part of stops there. The row stays, and this same button puts it back.'
            : 'It returns to the Origins tab as it was. A link that would now close a loop is refused.'}
        </p>
        {ask && (
          <p className="quoted">
            <b>{ask.name}</b> ← {ask.origin}
          </p>
        )}
        <NoteField label="Note" value={note} placeholder="Why — kept in the audit log"
                   onChange={setNote} />
        {/* in the dialog, not behind it: the page under a modal is inert */}
        {said && <p className="err" role="alert">{said}</p>}
      </Confirm>

      <Confirm
        open={!!naming}
        title="Change the names?"
        verb="Change them"
        busy={busy}
        onCancel={() => { setNaming(null); setNote('') }}
        onOk={rename}
      >
        {said && <p className="err" role="alert">{said}</p>}
        <p>
          This link becomes a link between the two names typed here, and any
          chain it was part of is rejoined by them. Its story, notes and
          comments stay. The same pair told in another language is a row of
          its own and keeps its names. The names it has now are kept in the
          audit log, which is the way back.
        </p>
        <div className="field">
          <label htmlFor="og-rn-name">Name</label>
          <input id="og-rn-name" maxLength={40} value={names.name}
                 onChange={(e) => setNames({ ...names, name: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="og-rn-origin">Came from</label>
          <input id="og-rn-origin" maxLength={40} value={names.origin}
                 onChange={(e) => setNames({ ...names, origin: e.target.value })} />
        </div>
        <NoteField label="Note" value={note} placeholder="Why — kept in the audit log"
                   onChange={setNote} />
      </Confirm>

      <Confirm
        open={!!flagged}
        title="Reports and removal requests"
        verb="Close them"
        busy={busy}
        onCancel={() => { setFlagged(null); setNote('') }}
        onOk={closeFlags}
      >
        {flagged && (
          <p className="quoted">
            <b>{flagged.name}</b> ← {flagged.origin}
          </p>
        )}
        {flags.filter((f) => f.status === 'OPEN').map((f) => (
          <p key={f.id}>
            <b>{f.kind === 'remove' ? 'Remove' : 'Report'} · {f.reason}</b>
            {f.requested_by && <span className="hash"> · {f.requested_by}</span>}
            <span className="hash"> · <When at={f.created_at} /></span>
            {f.detail && <><br />{f.detail}</>}
          </p>
        ))}
        <p>Closing them does nothing to the link. Hide is its own button on the row.</p>
        <NoteField label="Note" value={note} placeholder="What was decided — kept in the audit log"
                   onChange={setNote} />
        {said && <p className="err" role="alert">{said}</p>}
      </Confirm>
    </div>
  )
}
