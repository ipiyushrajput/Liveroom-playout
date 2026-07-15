import { useState } from 'react'
import { api } from '../api.js'

const KIND_LABEL = { 'srt-caller': 'SRT →', 'srt-listener': 'SRT ⇐', rtmp: 'RTMP' }

const OUTPUT_KINDS = [
  ['srt-listener', 'SRT listener', 'This server listens; your transcoder/player calls in (MediaLive, ffplay, OBS…)'],
  ['srt-caller', 'SRT caller', 'Push to a remote SRT listener (MediaConnect, another server)'],
  ['rtmp', 'RTMP push', 'Push to any RTMP ingest (YouTube, Twitch, nginx-rtmp…)'],
]

function GoLiveModal({ cid, onClose, onError }) {
  const [kind, setKind] = useState('srt-listener')
  const [targets, setTargets] = useState({
    'srt-listener': '9998', 'srt-caller': '', rtmp: '',
  })

  const placeholder = {
    'srt-listener': 'port, e.g. 9998',
    'srt-caller': 'srt://host:9998',
    rtmp: 'rtmp://host/app/streamkey',
  }

  const go = () => {
    const target = (targets[kind] || '').trim()
    if (!target) { onError(new Error('enter the output target first')); return }
    api.addOutput(cid, kind, target).then(onClose).catch(onError)
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>GO LIVE — add an output</h3>
        <div className="hint">
          The HLS preview is already running. Pick the live output form — you can
          add several (e.g. SRT to your transcoder + RTMP to a social platform).
        </div>
        <div className="golive-kinds">
          {OUTPUT_KINDS.map(([k, title, sub]) => (
            <label key={k} className={`radio-card ${kind === k ? 'active' : ''}`}>
              <input type="radio" checked={kind === k} onChange={() => setKind(k)} />
              <div style={{ flex: 1 }}>
                <div className="rc-title">{title}</div>
                <div className="rc-sub">{sub}</div>
                {kind === k && (
                  <input className="rc-input" placeholder={placeholder[k]}
                         value={targets[k]} autoFocus
                         onChange={(e) => setTargets({ ...targets, [k]: e.target.value })} />
                )}
              </div>
            </label>
          ))}
        </div>
        <div className="row">
          <button className="btn live-btn" onClick={go}>GO LIVE</button>
          <button className="btn ghost" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

export default function PageHead({ cid, status, assets, onError }) {
  const [showGoLive, setShowGoLive] = useState(false)
  const running = status?.running
  const outputs = status?.outputs || []
  const onAirAsset = assets.find((a) => a.id === status?.current_asset_id)
  const programLabel = running
    ? (onAirAsset ? onAirAsset.name : 'Slate / Filler')
    : '—'

  return (
    <div className="page-head">
      <div>
        <div className="page-title">{status?.name || 'Liveroom'}</div>
        <div className="page-sub">
          {running ? <>on air · <b>{programLabel}</b> · {status.house_format}</>
                   : 'off air'}
        </div>
      </div>
      <div className={`live-pill ${running ? 'on' : ''}`}>
        <span className="dot" /> {running ? 'ON AIR' : 'OFF AIR'}
      </div>
      {running && outputs.map((o) => (
        <span key={o.id} className="output-chip" title={`restarts: ${o.restarts}`}>
          <span className={`dot ${o.connected ? '' : 'down'}`} />
          {KIND_LABEL[o.kind] || o.kind} {o.target}
          <button className="chip-x" title="stop this output"
                  onClick={() => api.removeOutput(cid, o.id).catch(onError)}>×</button>
        </span>
      ))}
      <div className="spacer" />
      {!running ? (
        <button className="btn" disabled={cid == null}
                onClick={() => api.start(cid).catch(onError)}>Start channel</button>
      ) : (
        <>
          <button className="btn live-btn" onClick={() => setShowGoLive(true)}>GO LIVE ➜</button>
          <button className="btn ghost" onClick={() => api.stop(cid).catch(onError)}>Stop</button>
        </>
      )}
      {showGoLive && (
        <GoLiveModal cid={cid} onClose={() => setShowGoLive(false)} onError={onError} />
      )}
    </div>
  )
}
