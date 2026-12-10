import { useEffect, useState } from 'react'
import { getApiHealth, getMiniAppEnvironment } from './api'
import { getTelegramWebApp } from './telegram'

type ApiState = 'loading' | 'ok' | 'error'

const navItems = [
  { id: 'home', label: 'Home' },
  { id: 'activity', label: 'Activity' },
  { id: 'add', label: 'Add', disabled: true },
  { id: 'accounts', label: 'Accounts' },
] as const

export default function App() {
  const [apiState, setApiState] = useState<ApiState>('loading')
  const [activeNav, setActiveNav] = useState('home')
  const [error, setError] = useState('')

  useEffect(() => {
    const webApp = getTelegramWebApp()
    if (webApp) {
      webApp.ready()
      webApp.expand()
      document.documentElement.dataset.theme = webApp.colorScheme
      const theme = webApp.themeParams
      if (theme.bg_color) document.documentElement.style.setProperty('--tma-bg', theme.bg_color)
      if (theme.text_color) document.documentElement.style.setProperty('--tma-text', theme.text_color)
      if (theme.hint_color) document.documentElement.style.setProperty('--tma-muted', theme.hint_color)
      if (theme.button_color) document.documentElement.style.setProperty('--tma-accent', theme.button_color)
      if (theme.button_text_color) document.documentElement.style.setProperty('--tma-accent-text', theme.button_text_color)
    }

    getApiHealth()
      .then(() => setApiState('ok'))
      .catch((cause: unknown) => {
        setApiState('error')
        setError(cause instanceof Error ? cause.message : 'Pocket Ledger API unavailable')
      })
  }, [])

  return (
    <main className="tma-shell">
      <header className="tma-header">
        <p>Pocket Ledger</p>
        <span className="tma-environment" data-testid="environment">
          TEST · {getMiniAppEnvironment()}
        </span>
      </header>

      <section className="tma-content" aria-live="polite">
        {apiState === 'loading' && <div className="tma-state">Loading Pocket Ledger...</div>}
        {apiState === 'error' && (
          <div className="tma-state tma-error" role="alert">
            {error}
          </div>
        )}
        {apiState === 'ok' && (
          <>
            <h1>{activeNav.charAt(0).toUpperCase() + activeNav.slice(1)}</h1>
            <p>Telegram Mini App foundation · financial writes disabled</p>
          </>
        )}
      </section>

      <nav className="tma-navigation" aria-label="Primary navigation">
        {navItems.map((item) => (
          <button
            type="button"
            key={item.id}
            disabled={'disabled' in item && item.disabled}
            aria-current={activeNav === item.id ? 'page' : undefined}
            onClick={() => setActiveNav(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>
    </main>
  )
}
