import { useEffect, useState } from 'react'
import { api, connectStatusWS } from './api.js'
import StatusBar from './components/StatusBar.jsx'
import Switcher from './components/Switcher.jsx'
import AssetLibrary from './components/AssetLibrary.jsx'
import Rundown from './components/Rundown.jsx'

export default function App() {
  const [channels, setChannels] = useState({})       // cid -> status
  const [cid, setCid] = useState(null)               // selected channel id
  const [assets, setAssets] = useState([])
  const [tab, setTab] = useState('switcher')
  const [error, setError] = useState(null)
  const [newName, setNewName] = useState('')

  const status = cid != null ? channels[String(cid)] : null

  const refreshAssets = (id = cid) => {
    if (id == null) return
    api.assets(id).then(setAssets).catch((e) => flash(e))
  }

  useEffect(() => {
    api.channels().then((list) => {
      if (list.length) setCid(list[0].id)
    }).catch((e) => flash(e))
    const close = connectStatusWS(setChannels)
    return close
  }, [])

  useEffect(() => { refreshAssets(cid) }, [cid])

  const flash = (e) => {
    setError(e.message || String(e))
    setTimeout(() => setError(null), 5000)
  }

  const createChannel = () => {
    api.createChannel(newName.trim() || `Channel ${Object.keys(channels).length + 1}`)
      .then((ch) => { setNewName(''); setCid(ch.id) })
      .catch(flash)
  }

  const deleteChannel = () => {
    if (!window.confirm(`Delete channel "${status?.name}" and all its assets/schedule?`)) return
    api.deleteChannel(cid)
      .then(() => api.channels().then((list) => setCid(list.length ? list[0].id : null)))
      .catch(flash)
  }

  const channelList = Object.values(channels).sort((a, b) => a.id - b.id)

  return (
    <div className="app">
      <div className="channelbar">
        <span className="channelbar-label">CHANNEL</span>
        <select value={cid ?? ''} onChange={(e) => setCid(Number(e.target.value))}>
          {channelList.map((c) => (
            <option key={c.id} value={c.id}>
              #{c.id} {c.name} {c.running ? '● LIVE' : ''}
            </option>
          ))}
        </select>
        <input placeholder="new channel name" value={newName}
               onChange={(e) => setNewName(e.target.value)} />
        <button className="btn" onClick={createChannel}>+ Create</button>
        {channelList.length > 1 && (
          <button className="btn small danger" onClick={deleteChannel}>delete channel</button>
        )}
      </div>

      <StatusBar cid={cid} status={status} assets={assets} onError={flash} />
      {error && <div className="error-banner">{error}</div>}

      <nav className="tabs">
        {['switcher', 'assets', 'rundown'].map((t) => (
          <button key={t} className={tab === t ? 'tab active' : 'tab'}
                  onClick={() => setTab(t)}>
            {t === 'switcher' ? 'Switcher' : t === 'assets' ? 'Asset Library' : 'Rundown'}
          </button>
        ))}
      </nav>
      {cid == null && <div className="panel">Create a channel to get started.</div>}
      {cid != null && tab === 'switcher' && (
        <Switcher cid={cid} status={status} assets={assets} onError={flash} />
      )}
      {cid != null && tab === 'assets' && (
        <AssetLibrary cid={cid} assets={assets} refresh={() => refreshAssets()} onError={flash} />
      )}
      {cid != null && tab === 'rundown' && (
        <Rundown cid={cid} assets={assets} status={status} onError={flash} />
      )}
    </div>
  )
}
