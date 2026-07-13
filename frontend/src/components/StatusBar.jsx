import { useState } from 'react'
import { api } from '../api.js'

export default function StatusBar({ status, assets, onError }) {
  const [showStart, setShowStart] = useState(false)
  const [srtUrl, setSrtUrl] = useState('')
  const [rtmpUrl, setRtmpUrl] = useState('')
  const running = status?.running
  const onAirAsset = assets.find((a) => a.id === status?.current_asset_id)
  const programLabel = running
    ? (onAirAsset ? onAirAsset.name : 'Slate / Filler')
    : 'OFF AIR'

  const start = () => {
    api.start(srtUrl.trim(), rtmpUrl.trim())
      .then(() => setShowStart(false))
      .catch(onError)
  }

  return (
    <header className="statusbar">
      <div className="brand">LIVEROOM<span>PLAYOUT</span></div>
      <div className={running ? 'onair live' : 'onair'}>
        {running ? '● ON AIR' : '○ OFF AIR'}
      </div>
      <div className="program" title="current program">{programLabel}</div>
      <div className="spacer" />
      {running && status?.outputs?.hls && (
        <div className="outputs">
          HLS: <code>{window.location.origin + status.outputs.hls}</code>
          {status.outputs.srt && <> | SRT: <code>{status.outputs.srt}</code></>}
          {status.outputs.rtmp && <> | RTMP: <code>{status.outputs.rtmp}</code></>}
        </div>
      )}
      {!running ? (
        <button className="btn primary" onClick={() => setShowStart(true)}>Start channel</button>
      ) : (
        <button className="btn danger" onClick={() => api.stop().catch(onError)}>Stop</button>
      )}
      {showStart && (
        <div className="modal-backdrop" onClick={() => setShowStart(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>Start channel</h3>
            <p className="hint">
              HLS output is always on (and powers the preview). Optionally add
              SRT and/or RTMP push destinations — e.g. a transcoder ingest.
            </p>
            <label>SRT push URL (optional)
              <input placeholder="srt://host:9998" value={srtUrl}
                     onChange={(e) => setSrtUrl(e.target.value)} />
            </label>
            <label>RTMP push URL (optional)
              <input placeholder="rtmp://host/app/streamkey" value={rtmpUrl}
                     onChange={(e) => setRtmpUrl(e.target.value)} />
            </label>
            <div className="row">
              <button className="btn primary" onClick={start}>Go on air</button>
              <button className="btn" onClick={() => setShowStart(false)}>Cancel</button>
            </div>
          </div>
        </div>
      )}
    </header>
  )
}
