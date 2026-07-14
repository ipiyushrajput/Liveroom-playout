import { useState } from 'react'
import { api } from '../api.js'

const KIND_LABEL = { 'srt-caller': 'SRT →', 'srt-listener': 'SRT ⇐', rtmp: 'RTMP' }

function GoLiveModal({ cid, onClose, onError }) {
  const [kind, setKind] = useState('srt-listener')
  const [srtUrl, setSrtUrl] = useState('')
  const [srtPort, setSrtPort] = useState('9998')
  const [rtmpUrl, setRtmpUrl] = useState('')

  const go = () => {
    const target = kind === 'rtmp' ? rtmpUrl.trim()
      : kind === 'srt-caller' ? srtUrl.trim()
      : srtPort.trim()
    if (!target) { onError(new Error('enter the output target first')); return }
    api.addOutput(cid, kind, target).then(onClose).catch(onError)
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>GO LIVE — add an output</h3>
        <p className="hint">
          HLS preview is already running. Pick the live output form; you can add
          several (e.g. SRT to your transcoder + RTMP to a social platform).
        </p>
        <div className="golive-kinds">
          <label className="radio">
            <input type="radio" checked={kind === 'srt-listener'}
                   onChange={() => setKind('srt-listener')} />
            SRT <b>listener</b> — this server listens; your transcoder/player calls in
          </label>
          {kind === 'srt-listener' && (
            <label>Port
              <input value={srtPort} onChange={(e) => setSrtPort(e.target.value)}
                     placeholder="9998" />
            </label>
          )}
          <label className="radio">
            <input type="radio" checked={kind === 'srt-caller'}
                   onChange={() => setKind('srt-caller')} />
            SRT <b>caller</b> — push to a remote SRT listener (e.g. MediaConnect/MediaLive)
          </label>
          {kind === 'srt-caller' && (
            <label>SRT URL
              <input value={srtUrl} onChange={(e) => setSrtUrl(e.target.value)}
                     placeholder="srt://host:9998" />
            </label>
          )}
          <label className="radio">
            <input type="radio" checked={kind === 'rtmp'}
                   onChange={() => setKind('rtmp')} />
            RTMP — push to an RTMP ingest (YouTube/Twitch/nginx-rtmp/…)
          </label>
          {kind === 'rtmp' && (
            <label>RTMP URL
              <input value={rtmpUrl} onChange={(e) => setRtmpUrl(e.target.value)}
                     placeholder="rtmp://host/app/streamkey" />
            </label>
          )}
        </div>
        <div className="row">
          <button className="btn primary" onClick={go}>GO LIVE</button>
          <button className="btn" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

export default function StatusBar({ cid, status, assets, onError }) {
  const [showGoLive, setShowGoLive] = useState(false)
  const running = status?.running
  const outputs = status?.outputs || []
  const onAirAsset = assets.find((a) => a.id === status?.current_asset_id)
  const programLabel = running
    ? (onAirAsset ? onAirAsset.name : 'Slate / Filler')
    : 'OFF AIR'

  return (
    <header className="statusbar">
      <div className="brand">LIVEROOM<span>PLAYOUT</span></div>
      <div className={running ? 'onair live' : 'onair'}>
        {running ? '● ON AIR' : '○ OFF AIR'}
      </div>
      <div className="program" title="current program">{programLabel}</div>
      <div className="spacer" />
      {running && (
        <div className="outputs">
          HLS: <code>{window.location.origin}{status.preview}</code>
          {outputs.map((o) => (
            <span key={o.id} className="output-chip" title={`restarts: ${o.restarts}`}>
              {KIND_LABEL[o.kind] || o.kind} <code>{o.target}</code>
              <button className="chip-x" title="stop this output"
                      onClick={() => api.removeOutput(cid, o.id).catch(onError)}>×</button>
            </span>
          ))}
        </div>
      )}
      {!running ? (
        <button className="btn primary" disabled={cid == null}
                onClick={() => api.start(cid).catch(onError)}>Start channel</button>
      ) : (
        <>
          <button className="btn live-btn" onClick={() => setShowGoLive(true)}>GO LIVE ➜</button>
          <button className="btn danger" onClick={() => api.stop(cid).catch(onError)}>Stop</button>
        </>
      )}
      {showGoLive && (
        <GoLiveModal cid={cid} onClose={() => setShowGoLive(false)} onError={onError} />
      )}
    </header>
  )
}
