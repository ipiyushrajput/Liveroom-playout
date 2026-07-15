import { useEffect, useState } from 'react'
import { api } from '../api.js'

function toLocalInputValue(d) {
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T` +
         `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export default function Rundown({ cid, assets, status, onError }) {
  const [items, setItems] = useState([])
  const [asRun, setAsRun] = useState([])
  const [assetId, setAssetId] = useState('')
  const [startAt, setStartAt] = useState(toLocalInputValue(new Date(Date.now() + 5 * 60000)))
  const [duration, setDuration] = useState('')
  const [note, setNote] = useState('')

  const refresh = () => {
    api.rundown(cid).then(setItems).catch(onError)
    api.asRun(cid).then(setAsRun).catch(() => {})
  }
  useEffect(() => { refresh(); const t = setInterval(refresh, 5000); return () => clearInterval(t) }, [cid])

  const add = () => {
    // datetime-local is in the user's local time; send as ISO with zone
    const iso = new Date(startAt).toISOString()
    api.addRundownItem(cid, {
      asset_id: Number(assetId),
      start_at: iso,
      duration: duration ? Number(duration) : null,
      note: note || null,
    }).then(() => { setNote(''); refresh() }).catch(onError)
  }

  const now = Date.now()

  return (
    <>
      <div className="card">
        <h3>Schedule an item</h3>
        <div className="row">
          <select value={assetId} onChange={(e) => setAssetId(e.target.value)}>
            <option value="">— pick an asset —</option>
            {assets.filter((a) => a.kind !== 'graphic').map((a) => (
              <option key={a.id} value={a.id}>
                #{a.id} {a.name} ({a.kind}{a.is_live ? ', live' : ''})
              </option>
            ))}
          </select>
          <input type="datetime-local" value={startAt}
                 onChange={(e) => setStartAt(e.target.value)} />
          <input type="number" min="1" placeholder="duration s (optional)"
                 style={{ maxWidth: 160 }}
                 value={duration} onChange={(e) => setDuration(e.target.value)} />
          <input placeholder="note (optional)" value={note}
                 onChange={(e) => setNote(e.target.value)} />
          <button className="btn" disabled={!assetId || !startAt} onClick={add}>
            Add to rundown
          </button>
        </div>
        <div className="hint">
          The scheduler fires TAKEs at each start time{status?.running ? '' :
            ' (channel must be on air for takes to execute)'}.
          A manual TAKE holds until the next scheduled boundary.
        </div>
      </div>

      <div className="dual">
        <div className="card">
          <div className="card-head">
            <h3>Rundown</h3>
            <span className="badge">{items.length} items</span>
          </div>
          <table className="table">
            <thead>
              <tr><th>Start (local)</th><th>Asset</th><th>Duration</th><th>Note</th><th /></tr>
            </thead>
            <tbody>
              {items.map((i) => {
                const t = new Date(i.start_at)
                const past = t.getTime() < now
                return (
                  <tr key={i.id} className={past ? 'past' : ''}>
                    <td>{t.toLocaleString()}</td>
                    <td><b>{i.asset ? i.asset.name : `#${i.asset_id}`}</b></td>
                    <td>{i.duration ? `${i.duration}s` : 'to end / next'}</td>
                    <td>{i.note || ''}</td>
                    <td>
                      <button className="btn ghost small"
                              onClick={() => api.deleteRundownItem(cid, i.id).then(refresh).catch(onError)}>
                        delete
                      </button>
                    </td>
                  </tr>
                )
              })}
              {items.length === 0 && (
                <tr><td colSpan="5" className="empty">Nothing scheduled.</td></tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="card">
          <div className="card-head">
            <h3>As-run log</h3>
            <span className="badge">what actually aired</span>
          </div>
          <table className="table">
            <thead><tr><th>Time</th><th>Program</th><th>Reason</th></tr></thead>
            <tbody>
              {asRun.map((e) => (
                <tr key={e.id}>
                  <td>{new Date(e.started_at).toLocaleTimeString()}</td>
                  <td><b>{e.asset_name}</b></td>
                  <td><span className="kind">{e.reason}</span></td>
                </tr>
              ))}
              {asRun.length === 0 && (
                <tr><td colSpan="3" className="empty">Nothing aired yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}
