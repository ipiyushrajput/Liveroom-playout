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
    <div className="library">
      <div className="panel">
        <h3>Upload a video file</h3>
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
            ? 'Drop a video (MP4/MOV/MKV) or image (PNG/JPG for graphics) here, or click to browse'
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

      <div className="panel">
        <h3>Add a URL source (SRT / RTMP / HLS / HTTP / MP4)</h3>
        <div className="url-form">
          <input placeholder="srt://host:port  ·  rtmp://host/app/key  ·  https://…/stream.m3u8  ·  https://…/file.mp4"
                 value={url} onChange={(e) => setUrl(e.target.value)} />
          <input placeholder="Name (optional)" value={urlName}
                 onChange={(e) => setUrlName(e.target.value)} />
          <select value={urlKind} onChange={(e) => setUrlKind(e.target.value)}>
            {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <button className="btn primary" disabled={!url.trim()} onClick={addUrl}>Add</button>
        </div>
        <div className="hint">
          Live URLs (srt/rtmp/rtsp/udp, live HLS) are pulled in realtime when taken;
          file URLs are paced like local clips.
        </div>
      </div>

      <div className="panel">
        <h3>Library ({assets.length})</h3>
        <table className="asset-table">
          <thead>
            <tr><th>ID</th><th>Name</th><th>Kind</th><th>Type</th><th>Info</th><th /></tr>
          </thead>
          <tbody>
            {assets.map((a) => (
              <tr key={a.id}>
                <td>{a.id}</td>
                <td title={a.location}>{a.name}</td>
                <td><span className={`kind kind-${a.kind}`}>{a.kind}</span></td>
                <td>{a.is_live ? 'LIVE' : a.source_type}</td>
                <td>
                  {a.width ? `${a.width}x${a.height} ` : ''}
                  {a.duration ? `· ${Math.round(a.duration)}s` : ''}
                  {a.video_codec ? ` · ${a.video_codec}` : ''}
                </td>
                <td>
                  <button className="btn small danger"
                          onClick={() => api.deleteAsset(cid, a.id).then(refresh).catch(onError)}>
                    delete
                  </button>
                </td>
              </tr>
            ))}
            {assets.length === 0 && (
              <tr><td colSpan="6" className="hint">No assets yet — upload a file or add a URL above.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
