import { useEffect, useRef, useState } from 'react'
import Hls from 'hls.js'
import { api } from '../api.js'

function ProgramMonitor({ running, src }) {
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

  return (
    <div className="monitor">
      {running ? (
        <video ref={videoRef} autoPlay muted playsInline controls />
      ) : (
        <div className="monitor-off">channel is off air</div>
      )}
      <div className="monitor-label">PROGRAM</div>
    </div>
  )
}

const LAYOUTS = [
  ['none', 'None'],
  ['lband', 'L-band'],
  ['top_band', 'Top band'],
  ['bottom_band', 'Bottom band'],
  ['pip', 'PIP'],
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
    <div className="panel">
      <h3>Overlays</h3>

      <div className="overlay-section">
        <div className="overlay-title">Squeeze layouts (L-band / bands / PIP)</div>
        <div className="overlay-row">
          {LAYOUTS.map(([v, l]) => (
            <button key={v}
                    className={`btn ${activeLayout === v || (v === 'none' && !live.layout) ? 'active-layout' : ''}`}
                    onClick={() => setLayout(v)}>
              {l}
            </button>
          ))}
        </div>
        <div className="overlay-row">
          <select value={artId} onChange={(e) => setArtId(e.target.value)}>
            <option value="">band/ad art: none (black)</option>
            {graphics.map((g) => (
              <option key={g.id} value={g.id}>{g.name}</option>
            ))}
          </select>
          <input type="number" min="1" placeholder="auto-remove after s (optional)"
                 value={durationS} onChange={(e) => setDurationS(e.target.value)} />
        </div>
        <div className="hint">
          Squeezes the program into a pocket with an eased animation; art image fills
          the band / sits behind the PIP. Upload art in Asset Library with kind
          “graphic”.
        </div>
      </div>

      <div className="overlay-section">
        <div className="overlay-title">Logo</div>
        <div className="overlay-row">
          <select value={logoId} onChange={(e) => setLogoId(e.target.value)}>
            <option value="">— pick logo image —</option>
            {graphics.map((g) => (
              <option key={g.id} value={g.id}>{g.name}</option>
            ))}
          </select>
          <select value={logoPos} onChange={(e) => setLogoPos(e.target.value)}>
            <option value="tl">top left</option>
            <option value="tr">top right</option>
            <option value="bl">bottom left</option>
            <option value="br">bottom right</option>
          </select>
          <button className="btn" disabled={!logoId}
                  onClick={() => api.overlay(cid, { logo_asset_id: Number(logoId), logo_pos: logoPos }).catch(onError)}>
            Set
          </button>
          <button className="btn" disabled={!live.logo_path}
                  onClick={() => api.overlay(cid, { logo_off: true }).catch(onError)}>Off</button>
        </div>
      </div>

      <div className="overlay-section">
        <div className="overlay-title">Static text</div>
        <div className="overlay-row">
          <input placeholder="Text on screen" value={text}
                 onChange={(e) => setText(e.target.value)} />
          <select value={textPos} onChange={(e) => setTextPos(e.target.value)}>
            <option value="top">top</option>
            <option value="center">center</option>
            <option value="bottom">bottom</option>
          </select>
          <button className="btn" disabled={!text.trim()}
                  onClick={() => api.overlay(cid, { text, text_pos: textPos }).catch(onError)}>Set</button>
          <button className="btn" disabled={!live.text}
                  onClick={() => api.overlay(cid, { text_off: true }).catch(onError)}>Off</button>
        </div>
      </div>

      <div className="overlay-section">
        <div className="overlay-title">Ticker & bug (instant)</div>
        <div className="overlay-row">
          <input placeholder="Ticker text (scrolls at the bottom)"
                 value={ticker} onChange={(e) => setTicker(e.target.value)} />
          <button className="btn" disabled={!ticker.trim()}
                  onClick={() => api.overlay(cid, { ticker }).catch(onError)}>Set</button>
          <button className="btn" disabled={!live.ticker}
                  onClick={() => api.overlay(cid, { ticker_off: true }).catch(onError)}>Off</button>
        </div>
        <div className="overlay-row">
          <input placeholder="Bug / channel name text (top right)"
                 value={bug} onChange={(e) => setBug(e.target.value)} />
          <button className="btn" disabled={!bug.trim()}
                  onClick={() => api.overlay(cid, { bug }).catch(onError)}>Set</button>
          <button className="btn" disabled={!live.bug}
                  onClick={() => api.overlay(cid, { bug_off: true }).catch(onError)}>Off</button>
        </div>
      </div>

      <div className="hint">
        On air — layout: <b>{live.layout || '—'}</b> · logo: <b>{live.logo_path ? live.logo_pos : '—'}</b> ·
        text: <b>{live.text || '—'}</b> · ticker: <b>{live.ticker || '—'}</b> · bug: <b>{live.bug || '—'}</b>
      </div>
    </div>
  )
}

const KIND_BADGE = { content: '', ad: 'AD', filler: 'FILL', graphic: 'IMG' }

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
    <div className="switcher">
      <ProgramMonitor running={running} src={status?.preview} />
      <div className="panel">
        <h3>Sources — click to TAKE</h3>
        {!running && <div className="hint">Start the channel to switch sources.</div>}
        <div className="source-grid">
          <button
            className={`source slate ${!currentId && running ? 'onair-src' : ''}`}
            disabled={!running || taking !== null}
            onClick={() => take('slate')}
          >
            <span className="source-name">SLATE / FILLER</span>
            <span className="source-meta">always available</span>
          </button>
          {playable.map((a) => (
            <button
              key={a.id}
              className={`source ${currentId === a.id ? 'onair-src' : ''}`}
              disabled={!running || taking !== null}
              onClick={() => take(a.id)}
              title={a.location}
            >
              <span className="source-name">
                {a.name} {KIND_BADGE[a.kind] && <em className="badge">{KIND_BADGE[a.kind]}</em>}
                {a.is_live && <em className="badge live-badge">LIVE</em>}
              </span>
              <span className="source-meta">
                {a.source_type === 'url' ? a.location.split('?')[0].slice(0, 42) :
                  (a.duration ? `${Math.round(a.duration)}s` : 'file')}
              </span>
              {taking === a.id && <span className="source-meta">connecting…</span>}
            </button>
          ))}
        </div>
      </div>
      <OverlayPanel cid={cid} status={status} assets={assets} onError={onError} />
    </div>
  )
}
