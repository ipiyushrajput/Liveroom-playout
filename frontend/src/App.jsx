import { useEffect, useState } from 'react'
import { api, connectStatusWS } from './api.js'
import StatusBar from './components/StatusBar.jsx'
import Switcher from './components/Switcher.jsx'
import AssetLibrary from './components/AssetLibrary.jsx'
import Rundown from './components/Rundown.jsx'

export default function App() {
  const [status, setStatus] = useState(null)
  const [assets, setAssets] = useState([])
  const [tab, setTab] = useState('switcher')
  const [error, setError] = useState(null)

  const refreshAssets = () => api.assets().then(setAssets).catch((e) => setError(e.message))

  useEffect(() => {
    refreshAssets()
    api.status().then(setStatus).catch(() => {})
    const close = connectStatusWS(setStatus)
    return close
  }, [])

  const flash = (e) => {
    setError(e.message || String(e))
    setTimeout(() => setError(null), 5000)
  }

  return (
    <div className="app">
      <StatusBar status={status} assets={assets} onError={flash} />
      {error && <div className="error-banner">{error}</div>}
      <nav className="tabs">
        {['switcher', 'assets', 'rundown'].map((t) => (
          <button key={t} className={tab === t ? 'tab active' : 'tab'}
                  onClick={() => setTab(t)}>
            {t === 'switcher' ? 'Switcher' : t === 'assets' ? 'Asset Library' : 'Rundown'}
          </button>
        ))}
      </nav>
      {tab === 'switcher' && (
        <Switcher status={status} assets={assets} onError={flash} />
      )}
      {tab === 'assets' && (
        <AssetLibrary assets={assets} refresh={refreshAssets} onError={flash} />
      )}
      {tab === 'rundown' && (
        <Rundown assets={assets} status={status} onError={flash} />
      )}
    </div>
  )
}
