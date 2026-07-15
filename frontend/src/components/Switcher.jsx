import { useEffect, useRef, useState } from 'react'
import Hls from 'hls.js'
import { api } from '../api.js'

function ProgramMonitor({ running, src, status }) {
  const videoRef = useRef(null)

  useEffect(() => {
    const video = videoRef.current
    if (!running || !video || !src) return undefined
    if (Hls.isSupported()) {
      const hls = new Hls({
        liveSyncDurationCount: 3,
        manifestLoadingRetryDelay: 2000,
        levelLoadingRetryDelay: 2000,
        fragLoadingRetryDelay: 2000,
        manifestLoadingMaxRetry: 30,
      })
      hls.loadSource(src)
      hls.attachMedia(video)
      hls.on(Hls.Events.ERROR, (_e, data) => {
        if (data.fatal) {
          setTimeout(() => { hls.loadSource(src); hls.startLoad() }, 2000)
        }
      })
      return () => hls.destroy()
    }
    video.src = src
    return () => { video.removeAttribute('src') }
  }, [running, src])

  const mins = status?.uptime ? Math.floor(status.uptime / 60) : 0

  return (
    <div className="card">
      <div className="card-head">
        <h3>Program monitor</h3>
      </div>
      {running ? (
        <div className="monitor">
          <video ref={videoRef} autoPlay muted playsInline controls />
          <div className="monitor-label">PROGRAM</div>
        </div>
      ) : (
        <div className="monitor-off">channel is off air — press “Start channel”</div>
      )}
      {running && (
        <>
          <div className="stats">
            <div className="stat"><div className="k">Uptime</div>
              <div className="v">{mins}m {Math.floor((status?.uptime || 0) % 60)}s</div></div>
            <div className="stat"><div className="k">Format</div>
              <div className="v">{status?.house_format}</div></div>
            <div className="stat"><div className="k">Live outputs</div>
              <div className="v">{(status?.outputs || []).length}</div></div>
            <div className="stat"><div className="k">Layout</div>
              <div className="v">{status?.overlays?.layout || 'full frame'}</div></div>
          </div>
          <div className="url-line">
            <span className="k">HLS</span>
            <code>{window.location.origin}{status.preview}</code>
          </div>
        </>
      )}
    </div>
  )
}

// mini pocket-preview icons: i = squeezed video position inside the frame
const LAYOUTS = [
  ['none', 'None', { inset: 0 }],
  ['lband', 'L-band', { right: 0, top: 0, width: '76%', height: '72%' }],
  ['top_band', 'Top band', { bottom: 0, left: 0, right: 0, height: '74%' }],
  ['bottom_band', 'Bottom band', { top: 0, left: 0, right: 0, height: '74%' }],
  ['pip', 'PIP', { left: '52%', top: '28%', width: '42%', height: '42%' }],
]

function OverlayPanel({ cid, status, assets, onError }) {
  const [ticker, setTicker] = useState('')
  const [bug, setBug] = useState('')
  const [artId, setArtId] = useState('')
  const [durationS, setDurationS] = useState('')
  const [logoId, setLogoId] = useState('')
  const [logoPos, setLogoPos] = useState('tr')
  const [text, setText] = useState('')
  const [textPos, setTextPos] = useState('bottom')
  const live = status?.overlays || {}
  const graphics = assets.filter((a) => a.kind === 'graphic')
  const activeLayout = live.layout || 'none'

  const setLayout = (layout) => {
    api.overlay(cid, {
      layout,
      art_asset_id: layout !== 'none' && artId ? Number(artId) : null,
      duration: layout !== 'none' && durationS ? Number(durationS) : null,
    }).catch(onError)
  }

  return (
    <div className="card">
      <h3>Overlays</h3>

      <div className="section">
        <div className="section-title">Squeeze layout</div>
        <div className="type-grid">
          {LAYOUTS.map(([v, label, geom]) => (
            <div key={v}
                 className={`type-opt ${activeLayout === v ? 'active' : ''}`}
                 onClick={() => setLayout(v)}>
              <span className="ic"><i style={geom} /></span>
              {label}
            </div>
          ))}
        </div>
        <div className="row">
          <select value={artId} onChange={(e) => setArtId(e.target.value)}>
            <option value="">band/ad art: none (black)</option>
            {graphics.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
          <input type="number" min="1" placeholder="auto-off s"
                 style={{ maxWidth: 120 }}
                 value={durationS} onChange={(e) => setDurationS(e.target.value)} />
        </div>
        <div className="hint">
          Squeezes the program into a pocket with an eased animation. Upload art
          images in the Asset Library with kind <b>graphic</b>.
        </div>
      </div>

      <div className="section">
        <div className="section-title">Logo</div>
        <div className="row">
          <select value={logoId} onChange={(e) => setLogoId(e.target.value)}>
            <option value="">— logo image —</option>
            {graphics.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
          <select value={logoPos} style={{ maxWidth: 130 }}
                  onChange={(e) => setLogoPos(e.target.value)}>
            <option value="tl">top left</option>
            <option value="tr">top right</option>
            <option value="bl">bottom left</option>
            <option value="br">bottom right</option>
          </select>
          <button className="btn small" disabled={!logoId}
                  onClick={() => api.overlay(cid, { logo_asset_id: Number(logoId), logo_pos: logoPos }).catch(onError)}>
            Set
          </button>
          <button className="btn ghost small" disabled={!live.logo_path}
                  onClick={() => api.overlay(cid, { logo_off: true }).catch(onError)}>Off</button>
        </div>
      </div>

      <div className="section">
        <div className="section-title">Static text</div>
        <div className="row">
          <input placeholder="Text on screen" value={text}
                 onChange={(e) => setText(e.target.value)} />
          <select value={textPos} style={{ maxWidth: 110 }}
                  onChange={(e) => setTextPos(e.target.value)}>
            <option value="top">top</option>
            <option value="center">center</option>
            <option value="bottom">bottom</option>
          </select>
          <button className="btn small" disabled={!text.trim()}
                  onClick={() => api.overlay(cid, { text, text_pos: textPos }).catch(onError)}>Set</button>
          <button className="btn ghost small" disabled={!live.text}
                  onClick={() => api.overlay(cid, { text_off: true }).catch(onError)}>Off</button>
        </div>
      </div>

      <div className="section">
        <div className="section-title">Ticker &amp; bug (instant)</div>
        <div className="row" style={{ marginBottom: 8 }}>
          <input placeholder="Ticker text (scrolls at the bottom)"
                 value={ticker} onChange={(e) => setTicker(e.target.value)} />
          <button className="btn small" disabled={!ticker.trim()}
                  onClick={() => api.overlay(cid, { ticker }).catch(onError)}>Set</button>
          <button className="btn ghost small" disabled={!live.ticker}
                  onClick={() => api.overlay(cid, { ticker_off: true }).catch(onError)}>Off</button>
        </div>
        <div className="row">
          <input placeholder="Bug / channel name (top right)"
                 value={bug} onChange={(e) => setBug(e.target.value)} />
          <button className="btn small" disabled={!bug.trim()}
                  onClick={() => api.overlay(cid, { bug }).catch(onError)}>Set</button>
          <button className="btn ghost small" disabled={!live.bug}
                  onClick={() => api.overlay(cid, { bug_off: true }).catch(onError)}>Off</button>
        </div>
      </div>

      <div className="hint">
        On air — layout <b>{live.layout || '—'}</b> · logo <b>{live.logo_path ? live.logo_pos : '—'}</b> ·
        text <b>{live.text || '—'}</b> · ticker <b>{live.ticker || '—'}</b> · bug <b>{live.bug || '—'}</b>
      </div>
    </div>
  )
}

const KIND_BADGE = {
  ad: ['AD', 'ad-badge'],
  filler: ['FILL', 'fill-badge'],
}

export default function Switcher({ cid, status, assets, onError }) {
  const running = status?.running
  const currentId = status?.current_asset_id
  const [taking, setTaking] = useState(null)
  const playable = assets.filter((a) => a.kind !== 'graphic')

  const take = (id) => {
    setTaking(id)
    const call = id === 'slate' ? api.takeSlate(cid) : api.take(cid, id)
    call.catch(onError).finally(() => setTaking(null))
  }

  return (
    <div className="grid">
      <div className="col">
        <ProgramMonitor running={running} src={status?.preview} status={status} />
        <div className="card">
          <div className="card-head">
            <h3>Sources — click to TAKE</h3>
            {!running && <span className="hint" style={{ margin: 0 }}>start the channel to switch</span>}
          </div>
          <div className="source-grid">
            <button
              className={`source slate ${!currentId && running ? 'onair-src' : ''}`}
              disabled={!running || taking !== null}
              onClick={() => take('slate')}
            >
              <span className="source-name">SLATE / FILLER</span>
              <span className="source-meta">always available</span>
            </button>
            {playable.map((a) => {
              const badge = KIND_BADGE[a.kind]
              return (
                <button
                  key={a.id}
                  className={`source ${currentId === a.id ? 'onair-src' : ''}`}
                  disabled={!running || taking !== null}
                  onClick={() => take(a.id)}
                  title={a.location}
                >
                  <span className="source-name">
                    {a.name}
                    {badge && <em className={`badge ${badge[1]}`}>{badge[0]}</em>}
                    {a.is_live && <em className="badge live-badge">LIVE</em>}
                  </span>
                  <span className="source-meta">
                    {a.source_type === 'url' ? a.location.split('?')[0].slice(0, 40) :
                      (a.duration ? `${Math.round(a.duration)}s clip` : 'file')}
                  </span>
                  {taking === a.id && <span className="source-meta">connecting…</span>}
                </button>
              )
            })}
          </div>
        </div>
      </div>
      <div className="col">
        <OverlayPanel cid={cid} status={status} assets={assets} onError={onError} />
      </div>
    </div>
  )
}
