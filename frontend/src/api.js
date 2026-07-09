const j = (r) => {
  if (!r.ok) return r.json().then((b) => { throw new Error(b.detail || r.statusText) })
  return r.json()
}

export const api = {
  health: () => fetch('/api/health').then(j),
  assets: () => fetch('/api/assets').then(j),
  uploadAsset: (file, kind, name, onProgress) =>
    new Promise((resolve, reject) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('kind', kind)
      if (name) fd.append('name', name)
      const xhr = new XMLHttpRequest()
      xhr.open('POST', '/api/assets')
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
  addUrlAsset: (url, kind, name) =>
    fetch('/api/assets/url', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ url, kind, name: name || null }),
    }).then(j),
  deleteAsset: (id) => fetch(`/api/assets/${id}`, { method: 'DELETE' }).then(j),

  status: () => fetch('/api/channel/status').then(j),
  start: (srt_url, rtmp_url) =>
    fetch('/api/channel/start', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ srt_url: srt_url || null, rtmp_url: rtmp_url || null }),
    }).then(j),
  stop: () => fetch('/api/channel/stop', { method: 'POST' }).then(j),
  take: (assetId) => fetch(`/api/channel/take/${assetId}`, { method: 'POST' }).then(j),
  takeSlate: () => fetch('/api/channel/take/slate', { method: 'POST' }).then(j),
  overlay: (body) =>
    fetch('/api/channel/overlay', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
    }).then(j),

  rundown: () => fetch('/api/rundown').then(j),
  addRundownItem: (item) =>
    fetch('/api/rundown', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(item),
    }).then(j),
  deleteRundownItem: (id) => fetch(`/api/rundown/${id}`, { method: 'DELETE' }).then(j),
  asRun: () => fetch('/api/rundown/asrun').then(j),
}

export function connectStatusWS(onStatus) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  let ws
  let closed = false
  const open = () => {
    ws = new WebSocket(`${proto}://${window.location.host}/ws`)
    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data)
        if (msg.type === 'status') onStatus(msg.data)
      } catch { /* ignore */ }
    }
    ws.onclose = () => { if (!closed) setTimeout(open, 2000) }
  }
  open()
  return () => { closed = true; ws && ws.close() }
}
