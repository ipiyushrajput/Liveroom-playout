import { useEffect, useState } from 'react'
import { api, connectStatusWS } from './api.js'
import PageHead from './components/StatusBar.jsx'
import Switcher from './components/Switcher.jsx'
import AssetLibrary from './components/AssetLibrary.jsx'
import Rundown from './components/Rundown.jsx'

const NAV = [
  ['switcher', 'Switcher', '▶'],
  ['assets', 'Asset Library', '▤'],
  ['rundown', 'Rundown', '🗓'],
]

export default function App() {
  const [channels, setChannels] = useState({})       // cid -> status
  const [cid, setCid] = useState(null)
  const [assets, setAssets] = useState([])
  const [tab, setTab] = useState('switcher')
  const [error, setError] = useState(null)
  const [newName, setNewName] = useState('')
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem('sidebarCollapsed') === '1')

  const status = cid != null ? channels[String(cid)] : null

  const refreshAssets = (id = cid) => {
    if (id == null) return
    api.assets(id).then(setAssets).catch(flash)
  }

  useEffect(() => {
    api.channels().then((list) => { if (list.length) setCid(list[0].id) }).catch(flash)
    return connectStatusWS(setChannels)
  }, [])

  useEffect(() => { refreshAssets(cid) }, [cid])

  const flash = (e) => {
    setError(e.message || String(e))
    setTimeout(() => setError(null), 5000)
  }

  const toggleSidebar = () => {
    setCollapsed((c) => {
      const next = !c
      localStorage.setItem('sidebarCollapsed', next ? '1' : '0')
      return next
    })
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
    <div className={`shell ${collapsed ? 'collapsed' : ''}`}>
      <aside className="sidebar">
        <div className="side-top">
          <div className="brand">
            <div className="logo">LR</div>
            {!collapsed && (
              <div>
                <h1>LIVEROOM</h1>
                <div className="sub">Cloud Playout Studio</div>
              </div>
            )}
          </div>
        </div>

        {!collapsed && (
          <div className="side-channels">
            <div className="side-label-sm">Channel</div>
            <select value={cid ?? ''} onChange={(e) => setCid(Number(e.target.value))}>
              {channelList.map((c) => (
                <option key={c.id} value={c.id}>
                  #{c.id} {c.name}{c.running ? ' — LIVE' : ''}
                </option>
              ))}
            </select>
            <div className="side-ch-new">
              <input placeholder="New channel…" value={newName}
                     onChange={(e) => setNewName(e.target.value)}
                     onKeyDown={(e) => e.key === 'Enter' && createChannel()} />
              <button onClick={createChannel} title="Create channel">＋</button>
            </div>
          </div>
        )}

        <nav className="side-nav">
          {NAV.map(([key, label, icon]) => (
            <button key={key} title={label}
                    className={`side-link ${tab === key ? 'active' : ''}`}
                    onClick={() => setTab(key)}>
              <span className="side-ic">{icon}</span>
              {!collapsed && <span>{label}</span>}
            </button>
          ))}
        </nav>

        <div className="side-bottom">
          <button className="side-toggle" onClick={toggleSidebar}
                  title={collapsed ? 'Expand' : 'Collapse'}>
            <span className="side-ic">{collapsed ? '»' : '«'}</span>
            {!collapsed && <span>Collapse</span>}
          </button>
          {!collapsed && channelList.length > 1 && (
            <button className="side-del" onClick={deleteChannel}>Delete this channel</button>
          )}
        </div>
      </aside>

      <main className="content">
        <PageHead cid={cid} status={status} assets={assets} onError={flash} />
        {error && <div className="error-banner">{error}</div>}
        {cid == null && <div className="card empty">Create a channel to get started.</div>}
        {cid != null && tab === 'switcher' && (
          <Switcher cid={cid} status={status} assets={assets} onError={flash} />
        )}
        {cid != null && tab === 'assets' && (
          <AssetLibrary cid={cid} assets={assets} refresh={() => refreshAssets()} onError={flash} />
        )}
        {cid != null && tab === 'rundown' && (
          <Rundown cid={cid} assets={assets} status={status} onError={flash} />
        )}
      </main>
    </div>
  )
}
