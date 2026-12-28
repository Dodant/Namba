import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorText } from '../../api'
import { showValue } from '../../format'
import { adm, type Page, type RemarkRow } from '../api'
import { RemarkDialog } from '../sheet'
import { useUrlFilters } from '../state'
import { Badge, Empty, Fail, Head, Loading, Pager, Table, When } from '../ui'

const PER = 50

const COLS = ['Comment', 'By', 'Beside', 'When', 'Status', '']

/** Every comment on the wiki, beside entries and links alike, newest first. */
export default function Comments({ onChange }: { onChange: () => void }) {
  const { get, set, offset } = useUrlFilters()
  const q = get('q')
  const status = get('status', 'ALL')
  const [box, setBox] = useState(q)
  const [got, setGot] = useState<Page<RemarkRow> | null>(null)
  const [err, setErr] = useState('')
  const [ask, setAsk] = useState<RemarkRow | null>(null)

  function load() {
    setErr('')
    adm.comments({ q, status, limit: PER, offset })
      .then(setGot, (e) => setErr(errorText(e)))
  }

  useEffect(load, [q, status, offset])

  return (
    <div className="page">
      <Head title="Comments" tally={got && `${got.total} comments`} />

      <div className="bar">
        <form
          className="field grow"
          onSubmit={(e) => {
            e.preventDefault()
            set({ q: box.trim() })
          }}
        >
          <label htmlFor="cm-q">Search</label>
          <input
            id="cm-q"
            type="search"
            value={box}
            placeholder="Words in a comment, or a nickname…"
            onChange={(e) => setBox(e.target.value)}
          />
        </form>
        <div className="field">
          <label htmlFor="cm-status">Status</label>
          <select id="cm-status" value={status} onChange={(e) => set({ status: e.target.value })}>
            <option value="ALL">All</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="HIDDEN">HIDDEN</option>
          </select>
        </div>
      </div>

      <Fail msg={err} onRetry={load} />

      {!got ? (
        !err && <Loading cols={COLS} />
      ) : got.rows.length ? (
        <>
          <Table cols={COLS}>
            {got.rows.map((c) => (
              <tr key={`${c.kind}-${c.id}`} className={c.status === 'ACTIVE' ? '' : 'dim'}>
                <td className="remark">{c.body}</td>
                <td className="tight">{c.author}</td>
                <td className="wide">
                  {c.kind === 'post' ? (
                    <Link to={`/content/${c.parent_id}`}>
                      <span className="num">{showValue(c.value, false)}</span> {c.title}
                    </Link>
                  ) : (
                    <Link to={`/origins?q=${encodeURIComponent(c.name)}`}>
                      {c.name} ← {c.origin}
                    </Link>
                  )}
                  {/* off the wiki with what it is beside, whatever its own status */}
                  {c.parent_status !== 'ACTIVE' && (
                    <span className="hash">
                      {c.kind === 'post' ? 'entry' : 'link'} {c.parent_status.toLowerCase()}
                    </span>
                  )}
                </td>
                <td className="tight"><When at={c.created_at} /></td>
                <td className="tight"><Badge>{c.status}</Badge></td>
                <td className="acts">
                  <button className="btn small" onClick={() => setAsk(c)}>
                    {c.status === 'ACTIVE' ? 'Hide' : 'Put back'}
                  </button>
                </td>
              </tr>
            ))}
          </Table>
          <Pager total={got.total} limit={PER} offset={offset}
                 onGo={(n) => set({ offset: String(n) })} />
        </>
      ) : (
        <Empty>{q || status !== 'ALL' ? 'Nothing matches.' : 'Nobody has said anything yet.'}</Empty>
      )}

      <RemarkDialog
        ask={ask}
        origin={ask?.kind === 'origin'}
        onClose={() => setAsk(null)}
        onDone={() => {
          load()
          onChange()
        }}
      />
    </div>
  )
}
