import { useRef, useState } from 'react'
import { api } from '../api.js'

const KINDS = [
  ['content', 'Content'],
  ['ad', 'Ad'],
  ['filler', 'Filler'],
  ['graphic', 'Graphic (image)'],
]

export default function AssetLibrary({ cid, assets, refresh, onError }) {
  const fileRef = useRef(null)
  const [kind, setKind] = useState('content')
  const [progress, setProgress] = useState(null)
  const [url, setUrl] = useState('')
  const [urlKind, setUrlKind] = useState('content')
  const [urlName, setUrlName] = useState('')
  const [dragOver, setDragOver] = useState(false)

  const upload = (file) => {
    if (!file) return
    setProgress(0)
    api.uploadAsset(cid, file, kind, null, setProgress)
      .then(() => { setProgress(null); refresh() })
      .catch((e) => { setProgress(null); onError(e) })
  }

  const addUrl = () => {
    api.addUrlAsset(cid, url.trim(), urlKind, urlName.trim())
      .then(() => { setUrl(''); setUrlName(''); refresh() })
      .catch(onError)
  }

  return (
    <div className="grid-narrow">
      <div className="col">
        <div className="card">
          <h3>Upload a file</h3>
          <div
            className={`dropzone ${dragOver ? 'over' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault(); setDragOver(false)
              upload(e.dataTransfer.files?.[0])
            }}
            onClick={() => fileRef.current?.click()}
          >
            {progress === null
              ? <>Drop a <b>video</b> (MP4/MOV/MKV) or an <b>image</b> (PNG/JPG for graphics) here,<br />or click to browse</>
              : `Uploading… ${progress}%`}
            <input ref={fileRef} type="file" accept="video/*,image/*,.ts,.mxf" hidden
                   onChange={(e) => upload(e.target.files?.[0])} />
          </div>
          <label className="inline">Tag as
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
        </div>

        <div className="card">
          <h3>Add a URL source</h3>
          <div className="field">
            <span>SRT · RTMP · RTSP · UDP · HLS · HTTP/MP4</span>
            <input placeholder="srt://host:port · rtmp://host/app/key · https://…/stream.m3u8"
                   value={url} onChange={(e) => setUrl(e.target.value)} />
          </div>
          <div className="row">
            <input placeholder="Name (optional)" value={urlName}
                   onChange={(e) => setUrlName(e.target.value)} />
            <select value={urlKind} style={{ maxWidth: 130 }}
                    onChange={(e) => setUrlKind(e.target.value)}>
              {KINDS.filter(([v]) => v !== 'graphic').map(([v, l]) =>
                <option key={v} value={v}>{l}</option>)}
            </select>
            <button className="btn" disabled={!url.trim()} onClick={addUrl}>Add</button>
          </div>
          <div className="hint">
            Live URLs (srt/rtmp/rtsp/udp, live HLS) are pulled in realtime when
            taken; file URLs are paced like local clips.
          </div>
        </div>
      </div>

      <div className="col">
        <div className="card">
          <div className="card-head">
            <h3>Library</h3>
            <span className="badge">{assets.length} assets</span>
          </div>
          <table className="table">
            <thead>
              <tr><th>ID</th><th>Name</th><th>Kind</th><th>Type</th><th>Info</th><th /></tr>
            </thead>
            <tbody>
              {assets.map((a) => (
                <tr key={a.id}>
                  <td>{a.id}</td>
                  <td title={a.location}><b>{a.name}</b></td>
                  <td><span className={`kind kind-${a.kind}`}>{a.kind}</span></td>
                  <td>{a.is_live ? 'LIVE' : a.source_type}</td>
                  <td className="hint" style={{ margin: 0 }}>
                    {a.width ? `${a.width}×${a.height}` : ''}
                    {a.duration ? ` · ${Math.round(a.duration)}s` : ''}
                    {a.video_codec ? ` · ${a.video_codec}` : ''}
                  </td>
                  <td>
                    <button className="btn ghost small"
                            onClick={() => api.deleteAsset(cid, a.id).then(refresh).catch(onError)}>
                      delete
                    </button>
                  </td>
                </tr>
              ))}
              {assets.length === 0 && (
                <tr><td colSpan="6" className="empty">No assets yet — upload a file or add a URL.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
