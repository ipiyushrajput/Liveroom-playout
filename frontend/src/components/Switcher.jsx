import { useEffect, useRef, useState } from 'react'
import Hls from 'hls.js'
import { api } from '../api.js'

function ProgramMonitor({ running }) {
  const videoRef = useRef(null)
  const hlsRef = useRef(null)

  useEffect(() => {
    const video = videoRef.current
    if (!running || !video) return undefined
    const src = '/preview/live.m3u8'
    if (Hls.isSupported()) {
      const hls = new Hls({
        liveSyncDurationCount: 3,
        manifestLoadingRetryDelay: 2000,
        levelLoadingRetryDelay: 2000,
        fragLoadingRetryDelay: 2000,
        manifestLoadingMaxRetry: 30,
      })
      hlsRef.current = hls
      hls.loadSource(src)
      hls.attachMedia(video)
      hls.on(Hls.Events.ERROR, (_e, data) => {
        // channel may still be spinning up its first segments — keep retrying
        if (data.fatal) {
          setTimeout(() => { hls.loadSource(src); hls.startLoad() }, 2000)
        }
      })
      return () => { hls.destroy(); hlsRef.current = null }
    }
    // Safari plays HLS natively
    video.src = src
    return () => { video.removeAttribute('src') }
  }, [running])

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

function OverlayPanel({ status, onError }) {
  const [ticker, setTicker] = useState('')
  const [bug, setBug] = useState('')
  const live = status?.overlays || {}
  return (
    <div className="panel">
      <h3>Overlays</h3>
      <div className="overlay-row">
        <input placeholder="Ticker text (scrolls at the bottom)"
               value={ticker} onChange={(e) => setTicker(e.target.value)} />
        <button className="btn" disabled={!ticker.trim()}
                onClick={() => api.overlay({ ticker }).catch(onError)}>Set</button>
        <button className="btn" disabled={!live.ticker}
                onClick={() => api.overlay({ ticker_off: true }).catch(onError)}>Off</button>
      </div>
      <div className="overlay-row">
        <input placeholder="Bug / channel name (top right)"
               value={bug} onChange={(e) => setBug(e.target.value)} />
        <button className="btn" disabled={!bug.trim()}
                onClick={() => api.overlay({ bug }).catch(onError)}>Set</button>
        <button className="btn" disabled={!live.bug}
                onClick={() => api.overlay({ bug_off: true }).catch(onError)}>Off</button>
      </div>
      <div className="hint">
        On air now — ticker: <b>{live.ticker || '—'}</b> · bug: <b>{live.bug || '—'}</b>
      </div>
    </div>
  )
}

const KIND_BADGE = { content: '', ad: 'AD', filler: 'FILL' }

export default function Switcher({ status, assets, onError }) {
  const running = status?.running
  const currentId = status?.current_asset_id
  const [taking, setTaking] = useState(null)

  const take = (id) => {
    setTaking(id)
    const call = id === 'slate' ? api.takeSlate() : api.take(id)
    call.catch(onError).finally(() => setTaking(null))
  }

  return (
    <div className="switcher">
      <ProgramMonitor running={running} />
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
          {assets.map((a) => (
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
      <OverlayPanel status={status} onError={onError} />
    </div>
  )
}
