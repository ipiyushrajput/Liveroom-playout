const j = (r) => {
  if (!r.ok) return r.json().then((b) => { throw new Error(b.detail || r.statusText) })
  return r.json()
}
const post = (url, body) =>
  fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body ?? {}),
  }).then(j)
const del = (url) => fetch(url, { method: 'DELETE' }).then(j)

export const api = {
  health: () => fetch('/api/health').then(j),

  channels: () => fetch('/api/channels').then(j),
  createChannel: (name) => post('/api/channels', { name }),
  deleteChannel: (cid) => del(`/api/channels/${cid}`),

  assets: (cid) => fetch(`/api/channels/${cid}/assets`).then(j),
  uploadAsset: (cid, file, kind, name, onProgress) =>
    new Promise((resolve, reject) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('kind', kind)
      if (name) fd.append('name', name)
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `/api/channels/${cid}/assets`)
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100))
      }
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) resolve(JSON.parse(xhr.responseText))
        else {
          let msg = xhr.statusText
          try { msg = JSON.parse(xhr.responseText).detail || msg } catch { /* ignore */ }
          reject(new Error(msg))
        }
      }
      xhr.onerror = () => reject(new Error('upload failed'))
      xhr.send(fd)
    }),
  addUrlAsset: (cid, url, kind, name) =>
    post(`/api/channels/${cid}/assets/url`, { url, kind, name: name || null }),
  deleteAsset: (cid, id) => del(`/api/channels/${cid}/assets/${id}`),

  status: (cid) => fetch(`/api/channels/${cid}/status`).then(j),
  start: (cid) => post(`/api/channels/${cid}/start`),
  stop: (cid) => post(`/api/channels/${cid}/stop`),
  take: (cid, assetId) => post(`/api/channels/${cid}/take/${assetId}`),
  takeSlate: (cid) => post(`/api/channels/${cid}/take/slate`),
  overlay: (cid, body) => post(`/api/channels/${cid}/overlay`, body),

  addOutput: (cid, kind, target) => post(`/api/channels/${cid}/outputs`, { kind, target }),
  removeOutput: (cid, outputId) => del(`/api/channels/${cid}/outputs/${outputId}`),

  rundown: (cid) => fetch(`/api/channels/${cid}/rundown`).then(j),
  addRundownItem: (cid, item) => post(`/api/channels/${cid}/rundown`, item),
  deleteRundownItem: (cid, id) => del(`/api/channels/${cid}/rundown/${id}`),
  asRun: (cid) => fetch(`/api/channels/${cid}/rundown/asrun`).then(j),
}

export function connectStatusWS(onChannels) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  let ws
  let closed = false
  const open = () => {
    ws = new WebSocket(`${proto}://${window.location.host}/ws`)
    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data)
        if (msg.type === 'status') onChannels(msg.channels)
      } catch { /* ignore */ }
    }
    ws.onclose = () => { if (!closed) setTimeout(open, 2000) }
  }
  open()
  return () => { closed = true; ws && ws.close() }
}
